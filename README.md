# ⚡ Anker Prime Monitor

> **Ứng dụng theo dõi công suất thời gian thực (1Hz), sức khỏe pin (SOH), đo hiệu suất truyền tải và điều khiển chuyên sâu cho hệ sinh thái sạc Anker Prime — hỗ trợ Trình duyệt (Web) & macOS.**

![Made by Hoazg](https://img.shields.io/badge/Made%20by-Hoazg-00A9E0?style=for-the-badge)
![Version](https://img.shields.io/badge/Version-v2.3.0-7C3AED?style=for-the-badge)
![Models](https://img.shields.io/badge/Anker%20Prime-11%20Models-0FBD58?style=for-the-badge)
![Non-Commercial](https://img.shields.io/badge/License-Non--Commercial-EF4444?style=for-the-badge)

---

## 🚀 Trải nghiệm ngay

- **🌐 Bản Web (Chrome / Edge — không cần cài đặt):**
  👉 **[https://hoazgg.github.io/Anker-Prime-Monitor/](https://hoazgg.github.io/Anker-Prime-Monitor/)**
- **🍎 Bản macOS (Apple Silicon · Native SwiftUI + Liquid Glass):**
  👉 **[Tải AnkerPrimeMonitor-v2.3.0.dmg (v2.3.0 Latest)](https://github.com/Hoazgg/Anker-Prime-Monitor/releases/tag/v2.3.0)**

> 💡 **Lưu ý Anker Cloud:** Tài khoản đăng ký tại Việt Nam chọn khu vực **Europe / Việt Nam (EU/VN)** khi đăng nhập. Riêng **Trạm sạc A2345**, nên ưu tiên kết nối qua **Anker Cloud MQTT** để ổn định và điều khiển không giới hạn khoảng cách Bluetooth.

---

## 🆕 Có gì mới ở v2.3.0 (Firebase & Đăng nhập Google · Đồng bộ 100% Mac ↔ Web)

- **🔥 Đăng nhập Google & Đồng bộ 2 chiều Mac ↔ Web (Firebase Auth + Firestore):**
  - Đồng bộ tự động lịch sử đo theo `S/N` và ngưỡng cảnh báo **Battery Guard** giữa macOS và Web cùng 1 tài khoản Google (**tuyệt đối KHÔNG lưu tài khoản/mật khẩu Anker lên Firebase** — mật khẩu Anker luôn giữ cục bộ mã hóa `AES-GCM`).
  - macOS dùng **Google OAuth 2.0 PKCE loopback (`127.0.0.1`)** mở trình duyệt hệ thống, tự lưu & làm mới token mã hóa `0600`.
- **📈 Biểu đồ Sức khỏe pin dài hạn (Battery Health Timeline):** Theo dõi đường cong `SOH %` và `Chu kỳ sạc` theo từng `S/N` qua thời gian (chạy được cả offline lẫn đồng bộ Firebase).
- **✨ Thư viện Màn hình chờ Cộng đồng (`240×240` Gallery):** Duyệt hình nền cộng đồng (kèm 3 mẫu Ngộ Không mặc định), thả tim ❤️, chia sẻ ảnh `240×240` từ máy lên thư viện và **1 chạm nạp thẳng lên A110B / A2687**.
- **📊 Benchmark Cộng đồng Ẩn danh theo Model:** Băm `S/N` 1 chiều bằng **SHA-256** (không lưu `S/N` thật), so sánh `SOH`, `Chu kỳ`, `Đỉnh tải W`, `Nhiệt độ` máy bạn với mặt bằng chung cộng đồng.
- **🔒 Gửi Debug Log bảo mật lên Firestore:** Ghi log chẩn đoán vào collection `debug_logs` (chỉ Admin đọc được).
- **🎨 Hoàn thiện Dark Mode & UX đồng bộ:** Sửa triệt để Dark Mode ô Email Cloud & khung VietQR (kèm `Escape` đóng modal), tự reset ảnh màn hình chờ & tự làm mới Benchmark ngay khi đổi model trên cả macOS và Web.

<details>
<summary><strong>📌 Lịch sử thay đổi v2.2.0 (so với v2.1.0)</strong></summary>

- Lưu tài khoản Cloud mã hóa AES-GCM + tự đăng nhập MQTT; macOS tự quét nền (~18s) và tự nối song song BLE các máy Anker ở gần, ưu tiên BLE tránh trùng thẻ Cloud.
- Sửa nạp ảnh màn hình chờ BLE bằng `chunkSize` động theo ATT MTU, nén `240×240` JPEG 4:4:4; sửa lệnh 12h/24h chuẩn `0x0207` TLV `0xA9` cho pin Gen 2; chỉ hiện Xoay màn hình gốc trên `A2687`.
- Đồng bộ full bộ mặt đồng hồ / theme PNG gốc sắc nét cho cả 11 dòng máy + lớp phủ đồng hồ Anker tách nền trong suốt (`10 / 09 · Jan. 14th / Tue.`) căn giữa chuẩn Retina `480×480`.
- Hỗ trợ đầy đủ `A1340/A1336` (2215): giải mã Chu kỳ, SOH, Wh tích lũy & lệnh điều khiển `0x0502–0x0505`; gỡ mục Remote Gateway để giao diện gọn hơn.

</details>

---

## ✨ Tính năng chính

- **Hỗ trợ trọn bộ 11 dòng Anker Prime:**
  - **Pin dự phòng:** `A110A (300W)`, `A110B (220W)`, `A110G (Wukong)`, `A1340 (250W)`, `A1336 (200W)`, `A1341`
  - **Trạm sạc & Củ sạc GaN / Qi2:** `A2345 (250W Station)`, `A2687 (160W)`, `A91B2 (240W 8-in-1)`, `A1903 (150W Base)`, `A25X7 (Qi2 Wireless)`
- **Giám sát Realtime 1Hz:** Công suất (`W`), điện áp (`V`), dòng (`A`), giao thức (`PD 3.1 / PPS / QC`), `SOH %`, chu kỳ sạc, nhiệt độ lõi, năng lượng phiên (`Wh / mAh`) & xuất `CSV`.
- **Đa thiết bị & Đo Hiệu suất truyền tải:** Chạy song song nhiều máy BLE + Anker Cloud MQTT, so sánh 2 máy tính hiệu suất truyền tải $\eta = (P_{\text{in}} / P_{\text{out}}) \times 100\%$.
- **Điều khiển chuyên biệt & Màn hình chờ:** Tùy chỉnh chế độ sạc, công suất cổng (`Custom W`), màn hình/đèn/chủ đề, tải ảnh/GIF/video `240×240` lên màn hình chờ, Thư viện cộng đồng và xuất **Báo cáo PNG 2x**.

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
