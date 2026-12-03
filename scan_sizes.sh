#!/bin/bash
# 用 robocopy /L 统计文件夹实际大小（不复制任何文件），比 du 快
scan_root() {
  local root="$1"
  for d in "$root"/*/ ; do
    [ -d "$d" ] || continue
    name="${d%/}"
    name="${name##*/}"
    winpath=$(cygpath -w "$d")
    bytes=$(cmd //c "chcp 65001>nul & robocopy \"$winpath\" NULL /L /E /BYTES /NFL /NDL /NJH /R:0 /W:0" 2>/dev/null \
      | awk '{for(i=1;i<=NF;i++) if($i=="Bytes" && $(i+1)==":"){print $(i+2); exit}}')
    if [ -n "$bytes" ]; then
      awk -v b="$bytes" -v n="$name" 'BEGIN{printf "%10.2f GB  %s\n", b/1073741824, n}'
    else
      echo "      N/A  $name"
    fi
  done
}

echo "===== D: 顶层文件夹 ====="
scan_root /d
echo ""
echo "===== C:\Users\27471 顶层文件夹 ====="
scan_root /c/Users/27471
echo ""
echo "===== 扫描完成 ====="
