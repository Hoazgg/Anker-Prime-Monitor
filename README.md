# ⚡ Anker Prime Monitor

> **Công cụ giám sát công suất, sức khỏe pin (SOH), đo hiệu suất truyền tải và điều khiển chuyên sâu cho toàn bộ hệ sinh thái sạc Anker Prime — chạy ngay trên Trình duyệt (Web Bluetooth + Cloud MQTT) & macOS.**

![Made by Hoazg](https://img.shields.io/badge/Made%20by-Hoazg-00A9E0?style=for-the-badge)
![Non-Commercial](https://img.shields.io/badge/License-Non--Commercial%20%7C%20All%20Rights%20Reserved-EF4444?style=for-the-badge)
![Models](https://img.shields.io/badge/Anker%20Prime-11%20Models%20Supported-0FBD58?style=for-the-badge)

> [!CAUTION]
> **DỰ ÁN CÁ NHÂN PHI LỢI NHUẬN — NGHIÊM CẤM MUA BÁN & SAO CHÉP DƯỚI MỌI HÌNH THỨC**
>
> Toàn bộ mã nguồn, giao diện và bản đóng gói của **Anker Prime Monitor** là dự án cá nhân hoàn toàn **phi lợi nhuận** thuộc bản quyền của **Hoazg (© 2026)**.
> **Nghiêm cấm** mua bán, kinh doanh, thương mại hóa, xóa/thay đổi tên tác giả hoặc sao chép mã nguồn dưới mọi hình thức khi chưa có sự đồng ý bằng văn bản của tác giả. Xem chi tiết tại tệp [LICENSE](./LICENSE).

---

## ✨ Tính năng nổi bật

- **Hỗ trợ trọn bộ 11 dòng Anker Prime:**
  - **Pin dự phòng:** `A110A (300W)`, `A110B (220W)`, `A110G (Wukong)`, `A1340 (250W)`, `A1336 (200W)`, `A1341`
  - **Trạm sạc & Củ sạc GaN / Qi2:** `A2345 (250W Station)`, `A2687 (160W)`, `A91B2 (240W 8-in-1)`, `A1903 (150W Base)`, `A25X7 (Qi2 Wireless)`
- **Theo dõi thời gian thực (Realtime 1Hz):**
  - Hình 3D thiết bị kèm hoạt ảnh cắm/rút cáp thật theo từng cổng (`C1–C4`, `A1–A2`).
  - Thông số chi tiết từng cổng: Công suất (`W`), Điện áp (`V`), Dòng điện (`A`), Giao thức sạc (`PD 3.1 / PPS / UFCS / QC`), sức khỏe pin (`SOH %`), chu kỳ sạc, nhiệt độ 2 cảm biến lõi (`ΔT`) và năng lượng phiên (`Wh / mAh`), xuất `CSV / Excel`.
- **Đa thiết bị song song & Đo Hiệu suất truyền tải:**
  - Kết nối đồng thời nhiều thiết bị **Bluetooth (Multi-BLE)** kết hợp **Anker Cloud Wi-Fi (AWS IoT MQTT)** không ngắt máy cũ.
  - Chế độ **⊞ Tổng quan (N máy)** và **◫ So sánh 2 máy** — chọn riêng từng cổng nguồn để tính chính xác **Hiệu suất truyền tải** $\eta = (P_{\text{in}} / P_{\text{out}}) \times 100\%$, công suất hao hụt trên cáp/mạch và hiệu suất tích luỹ `Wh`.
- **Điều khiển chuyên biệt theo từng dòng máy (BLE & Remote Cloud MQTT):**
  - `A2345`: Charging Mode (5 chế độ), Custom Mode & Charging Protocol, Clock Display / Theme / Timeout, Power Schedule, Độ sáng, Xoay núm.
  - `A110A / A110B / A110G / A1340 / A2687 / A1903`: Chế độ sạc AI/Performance/Longevity, xoay màn hình 4 chiều, ngôn ngữ, đồng hồ & tải ảnh/GIF màn hình chờ `240×240`.
- **Xuất Báo cáo thiết bị PNG 2x (5 mẫu giao diện):** Tự động giải mã tuần sản xuất từ S/N, chấm điểm sức khỏe pin thang 100 và xuất ảnh độ nét cao.

---

## 🚀 Cách sử dụng nhanh

### 1. Chạy trực tiếp trên Web (Không cần tải file)
- Mở trực tiếp tại: **[https://hoazgg.github.io/Anker-Prime-Monitor/](https://hoazgg.github.io/Anker-Prime-Monitor/)** bằng **Chrome hoặc Edge** (Windows / macOS / Android).
- Bấm **Kết nối** để dùng ngay **Web Bluetooth** (100% cục bộ trên trình duyệt).

### 2. Chạy kèm Anker Cloud MQTT (Theo dõi & Điều khiển từ xa qua Internet)
- **Chạy trên máy tính (0 thư viện phụ thuộc, chỉ cần Python 3 + OpenSSL):**
  ```bash
  python3 web-cloud-server/server.py
  ```
  Sau đó mở trình duyệt tại `http://localhost:8787` → vào tab **☁️ Anker Cloud** để đăng nhập.
- **Host trọn gói miễn phí lên Render.com:** Repo đã có sẵn `web-cloud-server/Dockerfile` và `web-cloud-server/render.yaml`, chỉ cần kết nối repo trên Render.com → Deploy để có 1 link `https://...` chạy cả **Web Bluetooth** lẫn **Anker Cloud MQTT**.

---

## 👨‍💻 Giới thiệu tác giả & Credit

- **Tác giả (Author / Creator):** **Hoazg**
- **Bản quyền:** `Made by Hoazg · Copyright © 2026`

> Xin chào, mình là **Hoazg**! **Anker Prime Monitor** là dự án cá nhân xuất phát từ niềm đam mê công nghệ sạc nhanh và mong muốn tự tay xây dựng một công cụ kiểm tra, giám sát pin & trạm sạc Anker Prime thật trực quan, chính xác và miễn phí cho cộng đồng người dùng cùng sở thích. Mọi tính năng từ giải mã giao thức BLE, biểu đồ thời gian thực, đo hiệu suất truyền tải cho tới điều khiển từ xa qua Cloud MQTT đều được mình tự tìm tòi và hoàn thiện từng bước.

---

## ☕ Ủng hộ tác giả (Buy Me a Coffee — VietQR)

Nếu bạn thấy **Anker Prime Monitor** hữu ích, giúp bạn kiểm tra pin/cáp dễ dàng hơn và muốn tiếp thêm động lực để mình tiếp tục duy trì, cập nhật thêm nhiều dòng thiết bị mới — bạn có thể quét mã VietQR bên dưới để mời mình một ly cà phê nhé! ❤️

<p align="center">
  <img src="./assets/donate_qr.jpg" alt="VietQR MB Bank - HUYNH LE HOANG - 0002701234567" width="280" />
</p>

- **Ngân hàng:** MB Bank (VietQR · Napas 247)
- **Chủ tài khoản:** `HUYNH LE HOANG`
- **Số tài khoản:** `0002701234567`

*(Mọi đóng góp hoàn toàn tự nguyện — ứng dụng luôn miễn phí cho mục đích sử dụng cá nhân phi lợi nhuận.)*

---

## 📜 Giấy phép & Bản quyền (License)

Bản quyền © 2026 **Hoazg**. Toàn quyền được bảo lưu (**All Rights Reserved**).
Dự án phát hành cho mục đích **cá nhân, phi lợi nhuận** — **nghiêm cấm mua bán, thương mại hóa và sao chép dưới mọi hình thức**. Vui lòng đọc kỹ tệp [LICENSE](./LICENSE).
