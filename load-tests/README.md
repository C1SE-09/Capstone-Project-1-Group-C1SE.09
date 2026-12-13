# Locust Load & Stress Test — KinderLog

Thư mục này chứa các kịch bản kiểm thử chịu tải (Load/Stress Test) bằng **Locust** (`FastHttpUser`) chạy trong môi trường Conda `py311`, nhắm tới VPS `https://160.191.87.202.sslip.io`.

## 1. Các kịch bản có sẵn

1. **`locustfile_school_admin.py`** (School Admin Web):
   - Đăng nhập 1 lần qua `POST /api/school-admin/login` (biến `ADMIN_USERNAME`, `ADMIN_PASSWORD`, mặc định `admin` / `123456`).
   - Đọc 7 endpoint `/api/admin/*` (`teachers`, `classes`, `parents`, `children`, `schedules`, `time-slots`, `rooms`) + luồng CRUD tự dọn dẹp (`POST`/`PUT`/`DELETE /api/admin/children` với tiền tố `LOCUST_TEST_`).
   - Tự động gọi `POST /api/school-admin/logout` khi kết thúc.
2. **`locustfile_mobile_flutter.py`** (Flutter Mobile App):
   - Chạy song song **50% `TeacherUser` + 50% `ParentUser`**.
   - Đăng nhập qua `POST /api/auth/login` (`TEACHER_USERNAME`/`TEACHER_PASSWORD` mặc định `comai`/`123456`, `PARENT_USERNAME`/`PARENT_PASSWORD` mặc định `tuan`/`123456`).
   - Gọi các API dashboard giáo viên, lớp học, danh sách bé và báo cáo phụ huynh; tự gọi `POST /api/auth/logout` khi dừng.

---

## 2. Cách chạy (Môi trường `py311`)

### Chạy giao diện Web UI (mặc định `http://localhost:8089`)

```bash
conda activate py311

# School Admin
locust -f load-tests/locustfile_school_admin.py --host https://160.191.87.202.sslip.io

# Flutter Mobile App
locust -f load-tests/locustfile_mobile_flutter.py --host https://160.191.87.202.sslip.io
```

### Chạy Headless CLI + Xuất HTML Report

```bash
# 1. Test Flutter Mobile App (100 users, tăng 10 users/giây, chạy 60 giây)
/home/shimarin/miniconda3/envs/py311/bin/locust \
  -f load-tests/locustfile_mobile_flutter.py \
  --host https://160.191.87.202.sslip.io \
  --headless -u 100 -r 10 -t 60s \
  --html load-tests/mobile_report.html

# 2. Test School Admin (100 users, tăng 10 users/giây, chạy 60 giây)
/home/shimarin/miniconda3/envs/py311/bin/locust \
  -f load-tests/locustfile_school_admin.py \
  --host https://160.191.87.202.sslip.io \
  --headless -u 100 -r 10 -t 60s \
  --html load-tests/admin_report.html
```

---

## 3. Lưu ý an toàn dữ liệu

- Nếu dừng test đột ngột giữa luồng `POST /api/admin/children` và `DELETE`, có thể còn sót bản ghi học sinh bắt đầu bằng `LOCUST_TEST_`. Có thể tìm theo từ khóa `LOCUST_TEST_` trên School Admin để xóa.
