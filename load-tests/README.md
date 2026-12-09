# JMeter Stress Test — School Admin (KinderLog)

Thư mục này chứa kịch bản Apache JMeter kiểm thử chịu tải (Stress Test) cho cổng **School Admin** trên VPS (`https://160.191.87.202.sslip.io`).

## 1. Cấu trúc kịch bản (`school_admin_stress_test.jmx`)

1. **`00 - Setup: School Admin Login` (`setUp Thread Group`)**:
   - Đăng nhập 1 lần qua `POST /api/school-admin/login` bằng tài khoản `-Jusername` / `-Jpassword`.
   - Trích xuất `access_token` và chia sẻ cho toàn bộ virtual users qua JMeter property `school_admin_token`.
2. **`01 - Stress Test: School Admin Mixed Read + CRUD` (`Thread Group`)**:
   - Mặc định **200 virtual users**, **ramp-up 60s**, chạy liên tục **240s** (4 phút), think time ngẫu nhiên ~`300ms ± 200ms`.
   - **Luồng Read (mỗi vòng lặp):**
     - `GET /api/school-admin/me`
     - `GET /api/admin/teachers`
     - `GET /api/admin/classes`
     - `GET /api/admin/parents`
     - `GET /api/admin/children`
     - `GET /api/admin/schedules`
     - `GET /api/admin/time-slots`
     - `GET /api/admin/rooms`
   - **Luồng Write CRUD tự dọn dẹp (mặc định 20% số vòng qua `ThroughputController`):**
     - `POST /api/admin/children` (tạo học sinh mang tiền tố `JMETER_TEST_...`)
     - `PUT /api/admin/children/{id}` (cập nhật thông tin)
     - `DELETE /api/admin/children/{id}` (xóa cứng ngay lập tức để không để lại dữ liệu rác)
3. **`99 - TearDown: School Admin Logout` (`tearDown Thread Group`)**:
   - Gọi `POST /api/school-admin/logout` để thu hồi session sau khi kết thúc test.

---

## 2. Cách chạy nhanh (Non-GUI + Xuất HTML Report)

> [!TIP]
> Nên chạy **mức nhẹ** (10–20 threads) trong 30 giây trước để kiểm chứng tài khoản và kết nối hoạt động bình thường, sau đó mới tăng lên **100 / 200 / 300 threads** để tìm điểm gãy (breaking point).

### Chạy bằng script wrapper (`run_school_admin_stress.sh`)

```bash
# 1. Cấp quyền thực thi (chỉ cần làm 1 lần)
chmod +x load-tests/run_school_admin_stress.sh

# 2. Chạy thử mức nhẹ (20 threads, ramp-up 10s, 30s)
./load-tests/run_school_admin_stress.sh \
  -u "admin_truong" \
  -p "MatKhauCuaBan" \
  -t 20 -r 10 -d 30

# 3. Chạy stress mức nặng mặc định (200 threads, ramp-up 60s, 240s)
./load-tests/run_school_admin_stress.sh \
  -u "admin_truong" \
  -p "MatKhauCuaBan"

# 4. Ép tải cực đại 300 threads trong 5 phút (300s)
./load-tests/run_school_admin_stress.sh \
  -u "admin_truong" \
  -p "MatKhauCuaBan" \
  -t 300 -r 60 -d 300
```

Nếu `jmeter` nằm ở thư mục riêng ngoài `$PATH`:

```bash
JMETER_BIN=/opt/apache-jmeter/bin/jmeter ./load-tests/run_school_admin_stress.sh -u "admin_truong" -p "MatKhauCuaBan"
```

### Chạy trực tiếp bằng lệnh `jmeter`

```bash
mkdir -p load-tests/results/manual_run
JVM_ARGS="-Xms512m -Xmx2g" jmeter -n \
  -t load-tests/school_admin_stress_test.jmx \
  -l load-tests/results/manual_run/results.jtl \
  -e -o load-tests/results/manual_run/html-report \
  -Jusername="admin_truong" \
  -Jpassword="MatKhauCuaBan" \
  -Jthreads=200 \
  -Jrampup=60 \
  -Jduration=240
```

---

## 3. Đọc kết quả HTML Dashboard Report

Sau khi chạy xong, mở file `load-tests/results/run_<timestamp>/html-report/index.html` bằng trình duyệt và kiểm tra các chỉ số chính:

- **APDEX & Error %**: Tỷ lệ lỗi HTTP (`Error %`) — nếu bắt đầu xuất hiện `502/503/504` hoặc timeout tăng đột biến, đó là dấu hiệu VPS / DB pool đã chạm ngưỡng bão hòa.
- **95th pct / 99th pct Response Time**: Thời gian phản hồi ở phân vị 95% và 99% (nên giữ dưới `2000ms` ở tải bình thường).
- **Throughput (Requests/sec)**: Thông lượng hệ thống đạt được trước khi tụt giảm hoặc tăng lỗi.

## 4. Lưu ý an toàn dữ liệu

- Nếu bạn bấm `Ctrl+C` ngắt ngang quá trình test khi request `POST /api/admin/children` vừa chạy xong nhưng chưa kịp chạy `DELETE`, có thể còn sót một vài bản ghi học sinh có tên bắt đầu bằng `JMETER_TEST_`.
- Bạn có thể lọc theo từ khóa `JMETER_TEST_` trên màn hình quản lý học sinh của School Admin hoặc gọi API xóa hàng loạt nếu cần dọn lại.

---

## 5. Kịch bản App Mobile Flutter (`mobile_flutter_stress_test.jmx`)

Chạy song song **50% Giáo viên (`01 - Mobile Teacher Flow`) + 50% Phụ huynh (`02 - Mobile Parent Flow`)**, mặc định **100 threads** (50 GV + 50 PH), ramp-up **30s**, thời gian **180s**:

```bash
chmod +x load-tests/run_mobile_flutter_stress.sh

# Chạy thử mức nhẹ (10 GV + 10 PH trong 30s)
./load-tests/run_mobile_flutter_stress.sh \
  --tu "<user_giao_vien>" --tp "<pass_gv>" \
  --pu "<user_phu_huynh>" --pp "<pass_ph>" \
  --tt 10 --pt 10 -r 10 -d 30

# Chạy mặc định 100 threads (50 GV + 50 PH trong 3 phút)
./load-tests/run_mobile_flutter_stress.sh \
  --tu "<user_giao_vien>" --tp "<pass_gv>" \
  --pu "<user_phu_huynh>" --pp "<pass_ph>"
```
