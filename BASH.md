
## In cấu trúc thư mục dự án sạch (bỏ qua `.gitignore`):

- `PYTHONIOENCODING=utf-8`: Tránh lỗi hiển thị ký tự vẽ nhánh (`├──`, `└──`) trên Windows/Git Bash.
- `git ls-files -co --exclude-standard`: Lấy toàn bộ file đã track (`-c`) và file chưa track (`-o`), loại trừ các mục bị ignore.
```bash
PYTHONIOENCODING=utf-8 python3 -c '
import subprocess, pathlib
files = set(subprocess.check_output(["git", "ls-files", "-co", "--exclude-standard"]).decode("utf-8").splitlines())
root = pathlib.Path(".")
def tree(dir_path, prefix=""):
    entries = [e for e in sorted(dir_path.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
               if any(e.relative_to(root).as_posix() == f or f.startswith(e.relative_to(root).as_posix() + "/") for f in files)]
    for i, e in enumerate(entries):
        is_last = (i == len(entries) - 1)
        c = "└── " if is_last else "├── "
        p = "    " if is_last else "│   "
        print(f"{prefix}{c}{e.name}")
        if e.is_dir():
            tree(e, prefix + p)
print(f"{root.resolve().name}/")
tree(root)
'

```
---

## Gộp toàn bộ source code sạch thành một file duy nhất:

- `git reset ... && rm -f`: Gỡ staging và xóa file `source_code_export.txt` cũ.
- `git grep -Il "" -- ':!...'`: Lấy danh sách file text đã track (`-I` tự bỏ qua file binary), loại trừ dữ liệu nặng (`data/`, `models/`, `.parquet`, `.pkl`,...) và file tĩnh.
- `grep -c "^FILE: "`: Đếm tổng số file đã được xuất.

```bash
git reset HEAD source_code_export.txt 2>/dev/null; rm -f source_code_export.txt

git grep -Il "" -- \
  ':!source_code_export.txt' \
  ':!*.gitignore' \
  ':!scripts/sql/*seed*.sql' \
  ':!data/*' \
  ':!models/*' \
  ':!*.npz' \
  ':!*.pkl' \
  ':!*.parquet' \
  ':!*.png' \
  ':!*.jpg' \
  ':!*.ico' \
  | while IFS= read -r file; do
      echo "=========================================="
      echo "FILE: $file"
      echo "=========================================="
      cat "$file"
      echo -e "\n"
    done > source_code_export.txt

grep -c "^FILE: " source_code_export.txt
```
---
## Tạo file patch chứa toàn bộ thay đổi hiện tại (không bao gồm file mới chưa track):

- `git diff HEAD`: Lấy chi tiết mọi chỉnh sửa (cả đã `git add` và chưa `git add`) so với commit cuối cùng.
- `> changes.patch`: Lưu kết quả diff thành file `.patch` để chia sẻ hoặc áp dụng lại sau bằng `git apply`.
```bash
git diff HEAD > changes.patch

```