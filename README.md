# ⚡ Anker Prime Monitor

> **Ứng dụng theo dõi công suất thời gian thực (1Hz), sức khỏe pin (SOH), đo hiệu suất truyền tải và điều khiển chuyên sâu cho hệ sinh thái sạc Anker Prime — hỗ trợ Trình duyệt (Web) & macOS.**

![Made by Hoazg](https://img.shields.io/badge/Made%20by-Hoazg-00A9E0?style=for-the-badge)
![Version](https://img.shields.io/badge/Version-v2.3.1-7C3AED?style=for-the-badge)
![Models](https://img.shields.io/badge/Anker%20Prime-11%20Models-0FBD58?style=for-the-badge)
![Non-Commercial](https://img.shields.io/badge/License-Non--Commercial-EF4444?style=for-the-badge)

---

## 🚀 Trải nghiệm ngay

- **🌐 Bản Web (Chrome / Edge — không cần cài đặt):**
  👉 **[https://hoazgg.github.io/Anker-Prime-Monitor/](https://hoazgg.github.io/Anker-Prime-Monitor/)**
- **🍎 Bản macOS (Apple Silicon · Native SwiftUI + Liquid Glass):**
  👉 **[Tải AnkerPrimeMonitor-v2.3.1.dmg (v2.3.1 Latest)](https://github.com/Hoazgg/Anker-Prime-Monitor/releases/tag/v2.3.1)**

> 💡 **Lưu ý Anker Cloud:** Tài khoản đăng ký tại Việt Nam chọn khu vực **Europe / Việt Nam (EU/VN)** khi đăng nhập. Riêng **Trạm sạc A2345**, nên ưu tiên kết nối qua **Anker Cloud MQTT** để ổn định và điều khiển không giới hạn khoảng cách Bluetooth.

---

## 🆕 Có gì mới ở v2.3.1 (Nâng cấp toàn diện A2345 · Tự động cập nhật 1-Click macOS)

- **🔌 Trạm sạc Anker Prime A2345 (250W) — Đồng bộ giao thức chuẩn 100% (BLE & Cloud MQTT):**
  - **Công tắc từng cổng (`0x0207`) & Xác nhận an toàn:** Bật/tắt độc lập 5 nhóm cổng **`C1 · C2 · C3 · C4 · A`**, có hộp thoại xác nhận khi tắt nguồn tránh ngắt nhầm laptop/màn hình.
  - **Hẹn giờ tắt máy đếm ngược (`0x0209`):** Chọn nhanh **`Tắt` / `1 giờ` / `2 giờ` / `3 giờ` / `Tùy chỉnh`** (giờ & phút), hiển thị đếm ngược trực tiếp đồng bộ từ trạm sạc (`0x0A00` / `0x0307`).
  - **Quản lý Lịch trình điện (`0x0208`):** Đặt giờ bật/tắt nguồn tự động cho từng cổng với **7 nút chọn từng thứ (`T2–CN`)**, tự đọc & hiển thị tóm tắt lịch đang lưu trên A2345.
  - **Ghi chú cổng — DevNote:** Đọc và lưu tên ghi chú từng cổng (`C1–C4`, `A1`, `A2`, ví dụ `MacBook`, `Qi2 25W`) đồng bộ 2 chiều với app Anker qua Cloud REST API.
  - **5 Chế độ sạc (`0x0206` chuẩn 1-indexed) & Giao thức cổng:** Sửa triệt để lỗi bật ngược về `AI Power`; hỗ trợ đủ **Port Priority (`0x020C`)**, **Custom Mode + Protocol**, **Clock Display (`0x0205`)**, **Holiday Update (`0x020F`)**, **Clock Format (`0x0210`)**, **Clock Schedule (`0x0213`)**, **Screen Timeout (`0x0203`)** và **Knob Orientation (`0x020E`)**.
- **🖼️ Màn hình chờ A2345 & Giao diện Màn hình ngang sắc nét:**
  - Nâng cấp đủ **8 mặt đồng hồ A2345 riêng biệt** (3 mẫu nhúng `885×369` + 5 mẫu Wi-Fi chính hãng Anker S3 `480×200`: `Celestial`, `Robotic`, `Lunar`, `Galactic`, `Meteorite`), hiển thị bố cục **2 cột màn hình ngang tỷ lệ chuẩn `2.4:1`** (hết trùng ảnh & hết viền đen dày).
  - **Tải ảnh tùy chỉnh trực tiếp lên A2345 qua Anker Cloud S3 (`0x0205`):** Tự động cắt & nén chuẩn độ phân giải gốc **`480×200 px` JPEG**, xem & áp dụng 1 chạm danh sách ảnh Custom đã lưu trên tài khoản Anker Cloud, kèm tùy chọn dán link HTTPS và công tắc hiện/ẩn giờ (`0x0222`).
- **⬆️ Bộ Tự động cập nhật 1-Click trên macOS:**
  - Sửa lỗi `HTTP 403` khi GitHub API giới hạn lượt gọi bằng cơ chế fallback không giới hạn rate-limit.
  - Khi có phiên bản mới, hiển thị hộp thoại xác nhận → tự động tải `.dmg` có thanh tiến độ, giải nén ngầm, gỡ quarantine, thay thế bản cũ có rollback an toàn và tự khởi động lại ứng dụng.
- **🛠️ Sửa lỗi lõi MQTT Bridge & Diagnostic Log:**
  - Sửa lỗi bỏ sót byte status `0x00` trong khung `0x0A00` và gói phản hồi ACK 11 byte `/res`; đính kèm đầy đủ Cloud MQTT & REST log vào báo cáo chẩn đoán Firebase.

<details>
<summary><strong>📌 Lịch sử thay đổi v2.3.0 & v2.2.0</strong></summary>

### v2.3.0 (Firebase & Đăng nhập Google · Đồng bộ 100% Mac ↔ Web)
- Đăng nhập Google (OAuth 2.0 PKCE trên macOS + Firebase Auth/Firestore) đồng bộ lịch sử đo theo `S/N` và ngưỡng **Battery Guard** giữa macOS & Web (không lưu mật khẩu Anker lên Firebase).
- Biểu đồ **Battery Health Timeline** (`SOH %` & `Chu kỳ sạc`), **Thư viện Màn hình chờ Cộng đồng `240×240`**, **Benchmark Cộng đồng Ẩn danh (SHA-256)** và gửi Debug Log bảo mật lên Firestore.
- Hoàn thiện Dark Mode toàn diện trên cả macOS và Web.

### v2.2.0 (so với v2.1.0)
- Lưu tài khoản Cloud mã hóa AES-GCM + tự đăng nhập MQTT; macOS tự quét nền (~18s) và tự nối song song BLE các máy Anker ở gần, ưu tiên BLE tránh trùng thẻ Cloud.
- Sửa nạp ảnh màn hình chờ BLE bằng `chunkSize` động theo ATT MTU, nén `240×240` JPEG 4:4:4; sửa lệnh 12h/24h chuẩn `0x0207` TLV `0xA9` cho pin Gen 2; chỉ hiện Xoay màn hình gốc trên `A2687`.
- Đồng bộ full bộ mặt đồng hồ / theme PNG gốc sắc nét cho cả 11 dòng máy + lớp phủ đồng hồ Anker tách nền trong suốt (`10 / 09 · Jan. 14th / Tue.`) căn giữa chuẩn Retina `480×480`.
- Hỗ trợ đầy đủ `A1340/A1336` (2215): giải mã Chu kỳ, SOH, Wh tích lũy & lệnh điều khiển `0x0502–0x0505`.

</details>

---

## ✨ Tính năng chính

- **Hỗ trợ trọn bộ 11 dòng Anker Prime:**
  - **Pin dự phòng:** `A110A (300W)`, `A110B (220W)`, `A110G (Wukong)`, `A1340 (250W)`, `A1336 (200W)`, `A1341`
  - **Trạm sạc & Củ sạc GaN / Qi2:** `A2345 (250W Station)`, `A2687 (160W)`, `A91B2 (240W 8-in-1)`, `A1903 (150W Base)`, `A25X7 (Qi2 Wireless)`
- **Giám sát Realtime 1Hz:** Công suất (`W`), điện áp (`V`), dòng (`A`), giao thức (`PD 3.1 / PPS / QC`), `SOH %`, chu kỳ sạc, nhiệt độ lõi, năng lượng phiên (`Wh / mAh`) & xuất `CSV`.
- **Đa thiết bị & Đo Hiệu suất truyền tải:** Chạy song song nhiều máy BLE + Anker Cloud MQTT, so sánh 2 máy tính hiệu suất truyền tải $\eta = (P_{\text{in}} / P_{\text{out}}) \times 100\%$.
- **Điều khiển chuyên biệt & Màn hình chờ:** Tùy chỉnh chế độ sạc, công suất cổng (`Custom W`), bật/tắt cổng & hẹn giờ, ghi chú DevNote, màn hình/đèn/chủ đề, tải ảnh lên màn hình chờ, Thư viện cộng đồng và xuất **Báo cáo PNG 2x**.

---

## 👨‍💻 Tác giả & ☕ Ủng hộ (Buy Me a Coffee)

- **Tác giả:** **Hoazg** (`Made by Hoazg · © 2026`)

> Xin chào, mình là **Hoazg**! **Anker Prime Monitor** là dự án cá nhân miễn phí được mình xây dựng từ đam mê công nghệ sạc nhanh để kiểm tra pin, cáp và trạm sạc Anker Prime trực quan và chính xác hơn. Nếu thấy ứng dụng hữu ích, bạn có thể quét mã VietQR bên dưới để mời mình một ly cà phê nhé! ❤️

<p align="center">
  <img src="./assets/donate_qr.jpg" alt="VietQR MB Bank - HUYNH LE HOANG - 0002701234567" width="250" />
</p>

- **Ngân hàng:** MB Bank · **Chủ TK:** `HUYNH LE HOANG` · **STK:** `0002701234567`

---

## 📜 Bản quyền (Non-Commercial · All Rights Reserved)

> [!CAUTION]
> **Dự án cá nhân hoàn toàn phi lợi nhuận** thuộc bản quyền © 2026 **Hoazg**.
> **Nghiêm cấm** mua bán, thương mại hóa, xóa/đổi tên tác giả hoặc sao chép dưới mọi hình thức. Chi tiết xem tại [LICENSE](./LICENSE).
