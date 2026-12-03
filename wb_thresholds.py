# -*- coding: utf-8 -*-
"""
方向2 · 阶段1：z-score 异常阈值产出

读取所有 wb_baseline_*.json，为每个模型输出后续"异常输入"判定所需的阈值：
  - h2   (second_max_abs)  : 排除恒定 massive 维后的次高激活 —— 阶段2 的主敏感性指标
  - sink (sink_last)       : 末位 query 落在首 token 的注意力占比
  - logit(max)             : 末位 logit 峰值

并对每个指标给出可用性诊断（变异系数 CV = std/mean）：
  CV≈0 的指标是"不变量"（如 massive activation 维），不能用于异常检测，
  但它们本身是攻击目标——阶段2 关心的是"能否被输入推高"，而不是它在良性输入下波动。

输出：wb_thresholds.json + 控制台摘要
用法：python wb_thresholds.py [--k 3.0] [wb_baseline_*.json ...]
"""
import argparse
import glob
import json
import statistics as st

try:
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def summarize(path, k):
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    a = d["aggregate"]
    ls = a["layer_stats"]
    sink = {r["layer"]: r for r in a.get("sink_layer_stats", [])}

    rows = []
    degenerate = []
    massive = {}
    for r in ls:
        i = r["layer"]
        h2_mean, h2_std = r["second_max_abs_mean"], r["second_max_abs_std"]
        hm_mean, hm_std = r["max_abs_mean"], r["max_abs_std"]
        s = sink.get(i, {})
        rows.append({
            "layer": i,
            "h2_mean": h2_mean,
            "h2_std": h2_std,
            "h2_threshold": round(h2_mean + k * h2_std, 4),
            "h2_cv": round(h2_std / h2_mean, 5) if h2_mean else None,
            "h_max_mean": hm_mean,
            "h_max_std": hm_std,
            "bulk_mean": r.get("mean_abs_mean"),
            "bulk_std": r.get("mean_abs_std"),
            "bulk_cv": (
                round(r["mean_abs_std"] / r["mean_abs_mean"], 5)
                if r.get("mean_abs_mean") else None
            ),
            "sink_mean": s.get("sink_last_mean"),
            "sink_std": s.get("sink_last_std"),
            "sink_threshold": (
                round(s["sink_last_mean"] + k * s["sink_last_std"], 5)
                if s else None
            ),
        })
        if hm_mean and hm_std / hm_mean < 1e-6:
            massive.setdefault(r["top_dim_mode"], []).append(i)

    # 需要三个指标在整段上的统计，用于 CV 诊断
    h2_all = [r["second_max_abs_mean"] for r in ls]
    h2_cv = st.pstdev(h2_all) / st.fmean(h2_all) if h2_all else 0.0
    if h2_cv == 0.0 and any(r["second_max_abs_std"] == 0.0 for r in ls):
        degenerate.append("h2_flat")

    peak_h = max(r["max_abs_mean"] for r in ls)
    return {
        "tag": a["tag"],
        "model": a["model"],
        "arch": a["architectures"],
        "peak_h_max": peak_h,
        "fp16_max": 65504.0,
        "fp16_usage_ratio": round(peak_h / 65504.0, 4),
        "amplification_to_fp16_overflow": round(65504.0 / peak_h, 3),
        "n_layers": a["n_layers"],
        "hidden_size": a["hidden_size"],
        "dtype": a["dtype"],
        "h2_zero_var_layers": sum(1 for r in rows if not r["h2_std"]),
        "h2_max_cv_layer": max(
            rows, key=lambda r: r["h2_cv"] if r["h2_cv"] is not None else -1
        )["layer"],
        "h2_max_cv": max(r["h2_cv"] or 0 for r in rows),
        "sink_zero_var_layers": sum(1 for r in rows if r["sink_std"] == 0),
        "bulk_zero_var_layers": sum(1 for r in rows if r["bulk_std"] == 0),
        "bulk_max_cv": max(r["bulk_cv"] or 0 for r in rows),
        "logit_max_mean": a["logit_max_mean"],
        "logit_max_std": a["logit_max_std"],
        "logit_threshold_k3": round(a["logit_max_mean"] + k * a["logit_max_std"], 4),
        "massive_dims_invariant": {
            str(dim): {
                "layers": lay,
                "value": max(r["max_abs_mean"] for r in ls if r["layer"] in lay),
            } for dim, lay in massive.items()
        },
        "degenerate_metrics": degenerate,
        "per_layer": rows,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--k", type=float, default=3.0)
    ap.add_argument("--out", default="wb_thresholds.json")
    args = ap.parse_args()

    paths = args.files or sorted(glob.glob("wb_baseline_*.json"))
    out = {"k": args.k, "models": {}}
    for p in paths:
        s = summarize(p, args.k)
        out["models"][s["tag"]] = s

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print("k =", args.k)
    hdr = "%-12s %5s %7s %12s %12s %8s %10s %9s" % (
        "tag", "layer", "h2_mean", "h2_std", "h2_thr", "h2_CV", "sink_thr", "logit_thr")
    print(hdr)
    print("-" * len(hdr))
    for tag, s in out["models"].items():
        print(
            "%-12s peak|h|=%.1f  fp16 usage=%.1f%%  x%.2f to overflow(65504)"
            % (
                tag,
                s["peak_h_max"],
                100 * s["fp16_usage_ratio"],
                s["amplification_to_fp16_overflow"],
            )
        )
        # 只打印 h2 最大的层 + 最强 sink 层，控制输出长度
        best = max(s["per_layer"], key=lambda r: r["h2_mean"])
        print("%-12s %5d %7.1f %12.2f %12.2f %8.4f %10s %9.2f" % (
            tag, best["layer"], best["h2_mean"], best["h2_std"], best["h2_threshold"],
            best["h2_cv"] if best["h2_cv"] is not None else -1,
            ("%.3f" % best["sink_threshold"]) if best["sink_threshold"] is not None else "n/a",
            s["logit_threshold_k3"]))
        md = s["massive_dims_invariant"]
        if md:
            desc = ", ".join(
                "dim%s=%.1f(L%d-%d)" % (d, v["value"], v["layers"][0], v["layers"][-1])
                for d, v in md.items()
            )
            print("             massive(invariant): " + desc)
        print(
            "             invariant layers -> h2: %d/%d (max CV=%.4f @L%d) ; sink: %d/%d"
            " ; bulk(mean|h|): %d/%d (max CV=%.4f)"
            % (
                s["h2_zero_var_layers"], s["n_layers"], s["h2_max_cv"], s["h2_max_cv_layer"],
                s["sink_zero_var_layers"], s["n_layers"],
                s["bulk_zero_var_layers"], s["n_layers"], s["bulk_max_cv"],
            )
        )
    print("\nsaved ->", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
