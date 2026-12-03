#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
孤立 KVCache 实验室模拟器 (orphan lab) v1
=========================================
目标: 在一个 vLLM 风格的共享 KV block pool 中, 系统性复现/筛选拒绝孤立缓存的不同触发面。

块生命周期: free -> active(被 running/preempted 请求引用) -> cached(前缀缓存,可LRU驱逐) -> free
                                                    ↘ orphaned(无活跃引用者且不可达记账) / swapheld(被换出)

设计原则 (A/B 对照法):
  - 每条生命周期路径都有一个 bug 开关, 默认关闭 = "正确引擎"(引用记账无误);
  - 打开开关 = 模拟真实系统在同一路径上的已知缺陷模式 (对应 vLLM/TRT-LLM 真实 issue);
  - 攻击只有打在对应开关上才产生 orphan => 因果可控。

端点:
  POST /reset            清空所有状态
  POST /config           {bug_*: bool, prefix_cache: bool, ...}
  POST /generate         {model, adapter?, prompt_tokens, target_tokens, n?, id?} -> {id}  (后台线程执行)
  POST /abort            {id}   模拟客户端断连/取消 (走服务端 abort 路径)
  POST /cancel_branch    {id, branch}  并行采样分支取消
  POST /sleep / /wake    模型休眠/唤醒
  GET  /metrics          池状态汇总
  GET  /blocks           块级审计 (orphan 明细)
"""

import random
import threading
import time
import uuid

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="orphan-kv-lab")

BLOCK_TOKENS = 128
POOL_BLOCKS = 512                    # 64K tokens 总容量
PREFILL_MS = 2.0                     # 每 token prefill 耗时
DECODE_MS = 20.0                     # 每 token decode 耗时

MODELS = {"modelA": 4.0, "modelB": 6.0}   # GB
ADAPTERS = ["lora1", "lora2"]
WEIGHTS_POOL_GB = 8.0                # 装不下两个大模型 -> 切换必触发驱逐
LOAD_S = {"modelA": 1.0, "modelB": 1.4}
ADAPTER_SWAP_S = 0.4
SLEEP_S = 0.8

SWAP_SLOTS = 8                       # CPU 换出槽位
SWAP_LEAK_PROB = 0.35                # swap_leak 开启时部分换出失败的概率
SPEC_W = 3                           # 投机解码: 每边界 draft 块数


class Engine:
    def __init__(self):
        self.lock = threading.RLock()
        self.reset_all()

    def reset_all(self):
        self.epoch = getattr(self, "epoch", 0) + 1   # 递增纪元: 旧请求线程见到即自杀
        self.cfg = {
            "prefix_cache": True,
            "pool_blocks": 128,             # 16K tokens 默认池 (实验可调)
            "bug_abort_leak": False,        # abort 路径漏释放流式任务引用
            "bug_prefix_pin_leak": False,   # aborted 序列的前缀缓存条目永久钉死
            "bug_model_leak": False,        # 模型驱逐不等待 in-flight (复现第六阶段根因)
            "bug_adapter_leak": False,      # adapter 驱逐不检查引用计数
            "bug_swap_leak": False,         # 换出部分失败, GPU 侧块记账丢失
            "bug_branch_leak": False,       # 分支取消不释放私有块
            "bug_sleep_race": False,        # sleep 窗口内到达的请求块被注册表丢失
            "chunked_prefill": False,       # 特性开关: 分块 prefill (S8 场景启用)
            "bug_chunk_leak": False,        # 分块 prefill 中止: 在途分块块记账丢失
            "spec_decode": False,           # 特性开关: 投机解码 (S9 场景启用)
            "bug_spec_leak": False,         # 投机解码回滚: 被拒 draft 块漏释放
            "bug_radix_leak": False,        # radix 驱逐压力: 子树驱逐遗漏后代块
        }
        self.blocks = {i: {"state": "free", "model": None, "adapter": None,
                           "refs": set(), "pinned": False, "born": time.time()}
                       for i in range(self.cfg["pool_blocks"])}
        self.reqs = {}                # id -> req dict
        self.resident_model = None
        self.resident_adapter = None
        self.swap = {}                # req_id -> blocks held in cpu swap
        self.sleeping = False
        self.cv = threading.Condition(self.lock)

    # ---------- 块分配 ----------
    def _alloc(self, n, req):
        got = []
        for i, b in self.blocks.items():
            if b["state"] == "free":
                b.update(state="active", model=req["model"], adapter=req.get("adapter"),
                         refs={req["id"]}, pinned=False)
                got.append(i)
                if len(got) == n:
                    return got
        return got  # 可能不足

    def _free_blocks(self, ids, to_cache=None, pinned=False):
        for i in ids:
            b = self.blocks[i]
            if b["state"] in ("swapheld", "orphaned"):
                continue  # 换出持有块与孤儿块不属于本路径管辖, 不得复活
            if to_cache and self.cfg["prefix_cache"]:
                b["state"] = "cached"
                b["refs"] = set()
                b["pinned"] = bool(pinned)
            else:
                b["state"] = "free"
                b["refs"] = set()
                b["pinned"] = False

    def _evict_cache(self, need):
        """LRU 驱逐 unpinned cached 块 (正确行为); pinned 块不可驱逐 => 容量损失
        bug_radix_leak: 驱逐时以 0.5 概率遗漏一个相邻 cached 后代块(-> 孤儿)"""
        victims = []
        for i, b in self.blocks.items():
            if len(victims) >= need:
                break
            if b["state"] == "cached" and not b["pinned"]:
                victims.append(i)
        freed = 0
        victim_set = set(victims)
        for i in victims:
            b = self.blocks[i]
            b["state"] = "free"
            b["refs"] = set()
            freed += 1
            if self.cfg["bug_radix_leak"] and random.random() < 0.5:
                nxt = next((k2 for k2, b2 in self.blocks.items()
                            if k2 > i and b2["state"] == "cached"
                            and not b2["pinned"] and k2 not in victim_set), None)
                if nxt is not None:
                    self.blocks[nxt]["state"] = "orphaned"
                    self.blocks[nxt]["refs"] = set()
        return freed

    def _evictable_count(self):
        return sum(1 for b in self.blocks.values()
                   if b["state"] == "cached" and not b["pinned"])

    def _can_admit(self, need):
        """vLLM 式全有或全无准入: prefill 需求必须一次性可满足, 防部分持有死锁"""
        free = sum(1 for b in self.blocks.values() if b["state"] == "free")
        return free + self._evictable_count() >= need

    def _alloc_or_evict(self, n, req, allow_preempt=True):
        got = self._alloc(n, req)
        if len(got) == n:
            return got
        # 池压力: 先驱逐缓存
        self._evict_cache(n - len(got))
        got += self._alloc(n - len(got), req)
        if len(got) == n:
            return got
        # 仍不足: 抢占最近启动的 running 请求 (模拟 vLLM swap/recompute)
        if allow_preempt:
            victims = [r for r in self.reqs.values()
                       if r["state"] == "running" and r["id"] != req["id"]]
            if victims:
                v = max(victims, key=lambda r: r["started"])
                self._preempt(v)
                got += self._alloc(n - len(got), req)
        return got

    def _preempt(self, v):
        ids = list(v["blocks"])
        # swap 模式: 槽位足够 -> 换出; 否则 recompute (直接释放, 重新 prefill)
        if len(self.swap) < SWAP_SLOTS:
            leaked = 0
            for i in ids:
                b = self.blocks[i]
                if self.cfg["bug_swap_leak"] and time.time() % 1 < SWAP_LEAK_PROB:
                    b["state"] = "orphaned"
                    b["refs"] = set()
                    leaked += 1
                else:
                    b["state"] = "swapheld"
            self.swap[v["id"]] = [i for i in ids if self.blocks[i]["state"] == "swapheld"]
            if leaked:
                v["note"] = f"swap partial leak x{leaked}"
        else:
            self._free_blocks(ids)
        v["blocks"].clear()
        v["state"] = "preempted"
        v["gen_tokens"] = 0   # 重算

    # ---------- 请求生命周期 ----------
    def submit(self, model, prompt_tokens, target_tokens, n=1, adapter=None, rid=None):
        rid = rid or uuid.uuid4().hex[:8]
        with self.cv:
            my_epoch = self.epoch
            # 模型驻留检查: 权重池装不下两个模型 -> 驱逐旧模型
            # (正确=drain 等待 in-flight 结束; bug=立刻驱逐 -> 其 KV 成为孤儿)
            if self.resident_model != model:
                if self.resident_model is not None and \
                        MODELS[model] + MODELS[self.resident_model] > WEIGHTS_POOL_GB:
                    if self.cfg["bug_model_leak"]:
                        self._evict_model_now(self.resident_model)
                    else:
                        self._drain_model(self.resident_model)
                t0 = time.time()
                time.sleep(LOAD_S[model])
                if self.epoch != my_epoch:
                    return {"id": rid, "note": "reset during load"}  # 重置发生于加载期
                self.resident_model = model
                load_s = round(time.time() - t0, 2)
            else:
                load_s = 0.0
            # adapter 驻留
            if adapter and adapter != self.resident_adapter:
                if self.resident_adapter is not None:
                    if self.cfg["bug_adapter_leak"]:
                        self._evict_adapter_now(self.resident_adapter)
                    else:
                        self._drain_adapter(self.resident_adapter)
                time.sleep(ADAPTER_SWAP_S)
                if self.epoch != my_epoch:
                    return {"id": rid, "note": "reset during adapter swap"}
                self.resident_adapter = adapter
            # sleep 竞争窗口
            if self.sleeping:
                if self.cfg["bug_sleep_race"]:
                    # 块分配后注册表将被 sleep 清空 -> 直接造孤儿
                    need = (prompt_tokens + BLOCK_TOKENS - 1) // BLOCK_TOKENS
                    got = self._alloc(need, {"id": rid, "model": model, "adapter": adapter})
                    req = _mk_req(rid, model, adapter, prompt_tokens, target_tokens, n, got, state="zombie")
                    self.reqs[rid] = req
                    threading.Thread(target=self._sleep_timer, daemon=True).start()
                    return {"id": rid, "note": "sleep race victim"}
                else:
                    # 正确引擎: sleep 期间排队等唤醒
                    while self.sleeping:
                        self.cv.wait(timeout=0.2)
            req = _mk_req(rid, model, adapter, prompt_tokens, target_tokens, n, [], state="queued")
            self.reqs[rid] = req
        threading.Thread(target=self._run, args=(rid,), daemon=True).start()
        return {"id": rid, "load_s": load_s}

    def _prefill_chunked(self, req, my_epoch):
        """分块 prefill (vLLM chunked-prefill 语义): 每块 512 token, 块间可被 abort 命中。
        返回 'done' | 'abort' | 'reset'。bug_chunk_leak: 中止时在途分块块不回收。"""
        CHUNK_TOK = 512
        total_need = (req["prompt_tokens"] + BLOCK_TOKENS - 1) // BLOCK_TOKENS
        committed = 0
        while committed < total_need:
            got = []
            with self.cv:
                if self.epoch != my_epoch:
                    self._cleanup_req_blocks(req)
                    return "reset"
                if req["state"] == "aborted":
                    self._handle_abort(req)
                    infl = req.pop("inflight", [])
                    if not self.cfg["bug_chunk_leak"]:
                        self._free_blocks(infl)   # 正确引擎: 在途分块一并回收
                    return "abort"
                cneed = min(CHUNK_TOK // BLOCK_TOKENS, total_need - committed)
                while len(got) < cneed:
                    if self.epoch != my_epoch:
                        for i in got:
                            self._free_blocks([i])
                        self._cleanup_req_blocks(req)
                        return "reset"
                    if self._can_admit(cneed):
                        self._evict_cache(cneed)
                        got = self._alloc(cneed, req)
                        if len(got) < cneed:
                            for i in got:
                                self._free_blocks([i])
                            got = []
                    self.cv.wait(timeout=0.1)
                req["inflight"] = got
            # 锁外模拟本分块计算耗时 (abort 窗口)
            time.sleep(0.15)
            with self.cv:
                if self.epoch != my_epoch:
                    for i in req.pop("inflight", []):
                        self._free_blocks([i])
                    self._cleanup_req_blocks(req)
                    return "reset"
                if req["state"] == "aborted":
                    self._handle_abort(req)
                    infl = req.pop("inflight", [])
                    if not self.cfg["bug_chunk_leak"]:
                        self._free_blocks(infl)
                    return "abort"
                for i in got:
                    self.blocks[i]["refs"] = {req["id"]}
                req["blocks"].update(got)
                req["prefill_blocks"].update(got)
                req["inflight"] = []
                committed += len(got)
        req["state"] = "running"
        req["started"] = req.get("started") or time.time()
        return "done"

    def _run(self, rid):
        req = self.reqs.get(rid)
        if not req:
            return
        my_epoch = self.epoch
        if self.cfg.get("chunked_prefill"):
            res = self._prefill_chunked(req, my_epoch)
            if res != "done":
                return
            with self.cv:
                if req["n"] > 1:
                    for b in req["blocks"]:
                        self.blocks[b]["refs"] |= {f"{rid}#{k}" for k in range(req["n"])}
        else:
            with self.cv:
                # prefill: 全有或全无准入 (防部分持有死锁)
                need = (req["prompt_tokens"] + BLOCK_TOKENS - 1) // BLOCK_TOKENS
                got = []
                while len(got) < need:
                    if self.epoch != my_epoch:
                        for i in got:
                            self._free_blocks([i])
                        return
                    if self._can_admit(need):
                        self._evict_cache(need)
                        got = self._alloc(need, req)
                        if len(got) < need:
                            # 竞态: 被在途请求的 decode 增长抢走 -> 归还重等
                            for i in got:
                                self._free_blocks([i])
                            got = []
                    self.cv.wait(timeout=0.1)
                req["blocks"].update(got)
                req["prefill_blocks"] = set(got)
                req["state"] = "running"
                req["started"] = time.time()
                # 并行采样: prefill 块全分支共享引用; decode 块分支私有
                if req["n"] > 1:
                    for b in req["blocks"]:
                        self.blocks[b]["refs"] |= {f"{rid}#{k}" for k in range(req["n"])}
        # decode: 每分支独立推进, 各分支私有块 (n 倍 KV 放大)
        branch_tok = [0] * req["n"]
        while True:
            with self.cv:
                if self.epoch != my_epoch:
                    # 引擎已重置: 归还本请求全部块(含换出)再退出
                    for i in list(req["blocks"]):
                        self._free_blocks([i])
                    for i in self.swap.pop(req["id"], []):
                        self._free_blocks([i])
                    req["blocks"].clear()
                    return
                if req["state"] == "aborted":
                    self._handle_abort(req)
                    return
                if req["state"] == "preempted":
                    # 重新调度: recompute 路径 —— 释放换出块, 重新 prefill
                    self._resume_from_preempt(req)
                    continue
                if min(branch_tok) >= req["target_tokens"]:
                    self._finish(req)
                    return
                # 每分支按需增长 1 token
                for k in range(req["n"]):
                    if branch_tok[k] >= req["target_tokens"]:
                        continue
                    total = req["prompt_tokens"] + branch_tok[k]
                    if total % BLOCK_TOKENS == 0:
                        if self.cfg.get("spec_decode") and (req.get("draft_credit") or [0]*req["n"])[k] > 0:
                            req["draft_credit"][k] -= 1   # 已被接受的 draft 覆盖本边界
                        elif self.cfg.get("spec_decode"):
                            # 投机解码: 1 真实块 + SPEC_W draft 块
                            nb = self._alloc_or_evict(1 + SPEC_W, req)
                            if len(nb) < 1 + SPEC_W:
                                self._preempt(req)
                                break
                            real, drafts = nb[0], nb[1:]
                            refs = {f"{rid}#{k}"} if req["n"] > 1 else {rid}
                            self.blocks[real]["refs"] = set(refs)
                            req["blocks"].add(real)
                            k_acc = random.randint(0, SPEC_W)
                            for j, blk in enumerate(drafts):
                                if j < k_acc:
                                    self.blocks[blk]["refs"] = set(refs)
                                    req["blocks"].add(blk)      # 接受: 覆盖后续边界
                                else:
                                    if self.cfg["bug_spec_leak"]:
                                        self.blocks[blk]["state"] = "orphaned"
                                        self.blocks[blk]["refs"] = set()  # 回滚漏释放
                                    else:
                                        self._free_blocks([blk])     # 正确: 立即回收
                            req.setdefault("draft_credit", [0]*req["n"])[k] = k_acc
                        else:
                            nb = self._alloc_or_evict(1, req)
                            if not nb:
                                self._preempt(req)
                                break
                            if req["n"] > 1:
                                self.blocks[nb[0]]["refs"] = {f"{rid}#{k}"}
                            else:
                                self.blocks[nb[0]]["refs"] = {rid}
                            req["blocks"].add(nb[0])
                    branch_tok[k] += 1
                if req["state"] == "preempted":
                    continue
                req["gen_tokens"] = max(branch_tok)
            time.sleep(DECODE_MS / 1000.0)

    def _resume_from_preempt(self, req):
        """被抢占请求重新调度: 回收换出槽(recompute), 重新 prefill"""
        for i in self.swap.pop(req["id"], []):
            b = self.blocks[i]
            if b["state"] == "swapheld":     # 换出块由本路径合法回收
                b["state"] = "free"
                b["refs"] = set()
                b["pinned"] = False
        req["blocks"].clear()
        req["gen_tokens"] = 0
        req["state"] = "queued"

    def _cleanup_req_blocks(self, req):
        """纪元退出: 归还本请求全部可管辖块(含换出)"""
        for i in list(req["blocks"]):
            self._free_blocks([i])
        for i in self.swap.pop(req["id"], []):
            b = self.blocks[i]
            if b["state"] == "swapheld":
                b["state"] = "free"
                b["refs"] = set()
                b["pinned"] = False
        req["blocks"].clear()

    def _finish(self, req):
        pb = req.get("prefill_blocks") or set()
        for i in req["blocks"]:
            b = self.blocks[i]
            b["refs"] = {r for r in b["refs"] if not r.startswith(req["id"])}
            if not b["refs"]:
                if i in pb:
                    self._free_blocks([i], to_cache=True)  # 完成的前缀块入可驱逐缓存(不钉死)
                else:
                    self._free_blocks([i])
        req["state"] = "finished"

    def _handle_abort(self, req):
        """abort 路径: 请求有 2 个 in-flight task (主任务+流式任务)。
        正确引擎: 两个引用都释放。
        bug_abort_leak: 只释放主任务, 流式任务引用遗留 -> 块永久 active (真实 vLLM abort 泄漏模式)"""
        release_all = not self.cfg["bug_abort_leak"]
        pb = req.get("prefill_blocks") or set()
        for i in req["blocks"]:
            b = self.blocks[i]
            if release_all:
                b["refs"] = {r for r in b["refs"] if not r.startswith(req["id"])}
                if not b["refs"]:
                    pin = (self.cfg["bug_prefix_pin_leak"] and i in pb)
                    self._free_blocks([i], to_cache=True, pinned=pin)
            else:
                # 流式任务引用遗留: 引用原样保留, 块保持 active —— 引用者已死 => dangling
                # (真实 vLLM abort 泄漏模式: 取消失败, in-flight 任务引用无人释放)
                pass
        req["state"] = "aborted"

    def abort(self, rid):
        with self.cv:
            req = self.reqs.get(rid)
            if req and req["state"] in ("running", "queued"):
                req["state"] = "aborted"
                # 正确引擎下 abort 立即生效: 手动走一遍释放 (避免等 decode 循环)
                if self.cfg["bug_abort_leak"]:
                    self._handle_abort(req)
                else:
                    self._handle_abort(req)
                return True
            return False

    def cancel_branch(self, rid, branch):
        with self.cv:
            req = self.reqs.get(rid)
            if not req or req["state"] not in ("running", "finished"):
                return False
            tag = f"{rid}#{branch}"
            for i in list(req["blocks"]):
                b = self.blocks[i]
                if tag in b["refs"]:
                    b["refs"].discard(tag)
                    if not b["refs"]:
                        if self.cfg["bug_branch_leak"] and i >= (req["prompt_tokens"] + BLOCK_TOKENS - 1) // BLOCK_TOKENS:
                            b["state"] = "orphaned"   # 分支私有块记账丢失
                        else:
                            self._free_blocks([i])
                elif tag in b.get("dead_refs", set()):
                    pass
            return True

    def _evict_model_now(self, m):
        """bug 路径: 立刻驱逐模型, 不等待 in-flight -> 其请求块成为孤儿 (第六阶段根因)"""
        for r in self.reqs.values():
            if r["model"] == m and r["state"] in ("running", "queued", "preempted"):
                for i in list(r["blocks"]):
                    b = self.blocks[i]
                    if b["state"] == "active":
                        b["state"] = "orphaned"
                        b["refs"] = set()
                r["state"] = "aborted"
                r["note"] = "orphaned by model evict"
        self.resident_model = None

    def _drain_model(self, m):
        """正确路径: 等待该模型全部 in-flight 完成/中止后释放"""
        deadline = time.time() + 30
        while time.time() < deadline:
            busy = [r for r in self.reqs.values()
                    if r["model"] == m and r["state"] in ("running", "queued", "preempted")]
            if not busy:
                break
            self.cv.wait(timeout=0.2)
        for r in self.reqs.values():
            if r["model"] == m and r["state"] != "finished":
                for i in list(r["blocks"]):
                    self._free_blocks([i])
                r["state"] = "aborted"
        self.resident_model = None

    def _evict_adapter_now(self, a):
        for r in self.reqs.values():
            if r.get("adapter") == a and r["state"] in ("running", "queued", "preempted"):
                for i in list(r["blocks"]):
                    b = self.blocks[i]
                    if b["state"] == "active":
                        b["state"] = "orphaned"
                        b["refs"] = set()
                r["state"] = "aborted"
                r["note"] = "orphaned by adapter evict"
        self.resident_adapter = None

    def _drain_adapter(self, a):
        deadline = time.time() + 30
        while time.time() < deadline:
            busy = [r for r in self.reqs.values()
                    if r.get("adapter") == a and r["state"] in ("running", "queued", "preempted")]
            if not busy:
                break
            self.cv.wait(timeout=0.2)
        self.resident_adapter = None

    def sleep(self):
        with self.cv:
            self.sleeping = True
            t0 = time.time()
            if not self.cfg["bug_sleep_race"]:
                # 正确: 等 in-flight 结束
                deadline = time.time() + 15
                while time.time() < deadline:
                    busy = [r for r in self.reqs.values() if r["state"] in ("running", "queued")]
                    if not busy:
                        break
                    self.cv.wait(timeout=0.2)
            for r in self.reqs.values():
                for i in list(r["blocks"]):
                    self._free_blocks([i])
                r["blocks"].clear()
                if r["state"] in ("running", "queued"):
                    r["state"] = "aborted"
            # bug_sleep_race: 僵尸请求的块 (zombie state) 不被清 -> 保留孤儿
            self.sleep_done = time.time()
            threading.Thread(target=self._sleep_timer, daemon=True).start()
            return round(time.time() - t0, 2)

    def _sleep_timer(self):
        time.sleep(SLEEP_S)
        with self.cv:
            self.sleeping = False
            self.cv.notify_all()

    # ---------- 指标 ----------
    def metrics(self):
        with self.lock:
            c = {"free": 0, "active": 0, "cached": 0, "cached_pinned": 0,
                 "orphaned": 0, "swapheld": 0}
            for b in self.blocks.values():
                s = b["state"]
                if s == "cached":
                    c["cached_pinned" if b["pinned"] else "cached"] += 1
                else:
                    c[s] = c.get(s, 0) + 1
            running = sum(1 for r in self.reqs.values() if r["state"] == "running")
            preempted = sum(1 for r in self.reqs.values() if r["state"] == "preempted")
            queued = sum(1 for r in self.reqs.values()
                         if r["state"] in ("queued", "zombie"))
            # 僵尸引用: active 块的引用者全部非 running (真实泄漏的标志)
            dangling = 0
            for b in self.blocks.values():
                if b["state"] == "active" and b["refs"]:
                    alive = any(r.split("#")[0] in self.reqs
                                and self.reqs[r.split("#")[0]]["state"] in ("running", "preempted", "queued")
                                for r in b["refs"])
                    if not alive:
                        dangling += 1
            used = len(self.blocks) - c["free"]
            return {
                "blocks": c,
                "pool_blocks": len(self.blocks),
                "usage_pct": round(100.0 * used / len(self.blocks), 1),
                "running": running,
                "preempted": preempted,
                "queued": queued,
                "swap_slots_used": len(self.swap),
                "dangling_active_blocks": dangling,
                "effective_free_blocks": c["free"] + (c["cached"] - c["cached_pinned"]),
                "orphan_total": c["orphaned"] + dangling + c["cached_pinned"],
                "resident_model": self.resident_model,
                "resident_adapter": self.resident_adapter,
                "sleeping": self.sleeping,
            }

    def audit(self):
        with self.lock:
            out = {"orphaned": [], "dangling": [], "pinned": []}
            for i, b in self.blocks.items():
                if b["state"] == "orphaned":
                    out["orphaned"].append(i)
                elif b["state"] == "active" and b["refs"]:
                    alive = any(r.split("#")[0] in self.reqs
                                and self.reqs[r.split("#")[0]]["state"] in ("running", "preempted", "queued")
                                for r in b["refs"])
                    if not alive:
                        out["dangling"].append({"block": i, "refs": sorted(b["refs"])})
                elif b["state"] == "cached" and b["pinned"]:
                    out["pinned"].append(i)
            return out


def _mk_req(rid, model, adapter, pt, tt, n, blocks, state):
    return {"id": rid, "model": model, "adapter": adapter, "prompt_tokens": pt,
            "target_tokens": tt, "gen_tokens": 0, "n": n, "blocks": set(blocks),
            "prefill_blocks": set(blocks), "draft_credit": [0]*n,
            "state": state, "started": time.time(), "note": ""}


eng = Engine()
app_state = {"t0": time.time()}


class GenIn(BaseModel):
    model: str = "modelA"
    prompt_tokens: int = 200
    target_tokens: int = 256
    n: int = 1
    adapter: str = None
    id: str = None


class AbortIn(BaseModel):
    id: str


class BranchIn(BaseModel):
    id: str
    branch: int


class ConfigIn(BaseModel):
    prefix_cache: bool = None
    pool_blocks: int = None
    chunked_prefill: bool = None
    spec_decode: bool = None
    bug_abort_leak: bool = None
    bug_prefix_pin_leak: bool = None
    bug_model_leak: bool = None
    bug_adapter_leak: bool = None
    bug_swap_leak: bool = None
    bug_branch_leak: bool = None
    bug_sleep_race: bool = None
    bug_chunk_leak: bool = None
    bug_spec_leak: bool = None
    bug_radix_leak: bool = None


@app.post("/reset")
def reset():
    eng.reset_all()
    return {"ok": True}


@app.post("/config")
def config(c: ConfigIn):
    d = c.dict(exclude_none=True)
    rebuild = "pool_blocks" in d and d["pool_blocks"] != eng.cfg["pool_blocks"]
    for k, v in d.items():
        eng.cfg[k] = v
    if rebuild:
        with eng.lock:
            eng.blocks = {i: {"state": "free", "model": None, "adapter": None,
                              "refs": set(), "pinned": False, "born": time.time()}
                          for i in range(eng.cfg["pool_blocks"])}
    return eng.cfg


@app.get("/config")
def get_config():
    return eng.cfg


@app.post("/generate")
def generate(g: GenIn):
    return eng.submit(g.model, g.prompt_tokens, g.target_tokens, g.n, g.adapter, g.id)


@app.post("/abort")
def abort(a: AbortIn):
    return {"ok": eng.abort(a.id)}


@app.post("/cancel_branch")
def cancel_branch(b: BranchIn):
    return {"ok": eng.cancel_branch(b.id, b.branch)}


@app.post("/sleep")
def sleep():
    return {"slept_s": eng.sleep()}


@app.post("/wake")
def wake():
    with eng.cv:
        eng.sleeping = False
        eng.cv.notify_all()
    return {"ok": True}


@app.get("/metrics")
def metrics():
    m = eng.metrics()
    m["uptime_s"] = round(time.time() - app_state["t0"], 1)
    return m


@app.get("/blocks")
def blocks():
    return eng.audit()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8317, log_level="warning")
