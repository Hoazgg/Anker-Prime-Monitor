# ⚡ Anker Prime Monitor

> **Ứng dụng theo dõi công suất thời gian thực (1Hz), sức khỏe pin (SOH), đo hiệu suất truyền tải và điều khiển chuyên sâu cho hệ sinh thái sạc Anker Prime — hỗ trợ Trình duyệt (Web) & macOS.**

![Made by Hoazg](https://img.shields.io/badge/Made%20by-Hoazg-00A9E0?style=for-the-badge)
![Version](https://img.shields.io/badge/Version-v2.2.0-7C3AED?style=for-the-badge)
![Models](https://img.shields.io/badge/Anker%20Prime-11%20Models-0FBD58?style=for-the-badge)
![Non-Commercial](https://img.shields.io/badge/License-Non--Commercial-EF4444?style=for-the-badge)

---

## 🚀 Trải nghiệm ngay

- **🌐 Bản Web (Chrome / Edge — không cần cài đặt):**
  👉 **[https://hoazgg.github.io/Anker-Prime-Monitor/](https://hoazgg.github.io/Anker-Prime-Monitor/)**
- **🍎 Bản macOS (Apple Silicon · Native SwiftUI + Liquid Glass):**
  👉 **[Tải AnkerPrimeMonitor-v2.2.0.dmg (v2.2.0 Latest)](https://github.com/Hoazgg/Anker-Prime-Monitor/releases/tag/v2.2.0)**

> 💡 **Lưu ý Anker Cloud:** Tài khoản đăng ký tại Việt Nam chọn khu vực **Europe / Việt Nam (EU/VN)** khi đăng nhập. Riêng **Trạm sạc A2345**, nên ưu tiên kết nối qua **Anker Cloud MQTT** để ổn định và điều khiển không giới hạn khoảng cách Bluetooth.

---

## 🆕 Có gì mới ở v2.2.0 (so với v2.1.0)

| Hạng mục | v2.1.0 (cũ) | v2.2.0 (mới) |
| :--- | :--- | :--- |
| **Tự động kết nối (Auto-Connect)** | Mỗi lần mở app phải nhập lại mật khẩu Cloud và bấm quét/nối BLE thủ công | **Lưu tài khoản Cloud mã hóa AES-GCM** (macOS) / `localStorage` có công tắc (Web) + tự đăng nhập MQTT; macOS **tự quét & nối song song BLE** mọi máy Anker ở gần (`A110B`, `A2687`, `A2345`...) |
| **Chống trùng thẻ BLE & Cloud** | Cùng 1 máy (`S/N`) có thể hiện trùng 2 thẻ | Tự **ưu tiên BLE** khi ở gần và tự khôi phục thẻ Cloud khi ngắt BLE; bổ sung ghi chú ưu tiên Cloud cho **A2345** |
| **Nạp ảnh màn hình chờ BLE** | `chunkSize` cố định, dễ timeout trên macOS MTU; chưa đồng bộ đầy đủ lên Web | Tính **`chunkSize` động theo ATT MTU** thực tế, nén chuẩn `240×240` JPEG 4:4:4 ổn định cho `A110B` & `A2687` trên cả macOS & Web |
| **Mặt đồng hồ & Theme 11 dòng máy** | Web chỉ có 3 mặt cơ bản, ảnh mờ / bị cắt tỉ lệ; lớp phủ đồng hồ dạng chữ đơn giản | Đồng bộ **đủ cả 11 dòng máy** (gồm 3 nền **Ngộ Không `240×240`** trên `A110B`, bộ PNG gốc sắc nét không nén, khung preview đúng tỉ lệ `264×110` / `264×88` / `166×240` / `240×240`) + **lớp phủ đồng hồ Anker tách nền mới** căn giữa chuẩn Retina (`10 / 09`) |
| **Đồng hồ 12h/24h & Xoay màn hình** | Lệnh 12h/24h chưa khớp pin Gen 2; mục xoay màn hình hiện ở cả dòng không hỗ trợ | Sửa đúng `0x0207` TLV `0xA9` (`0 = 24h`, `1 = 12h`) cho `A110A/B/G/A1341`; chỉ hiển thị **Xoay màn hình gốc** trên `A2687` |
| **A1340 / A1336 (Gen 1 · 2215)** | Chỉ đọc thông số cơ bản | Giải mã đầy đủ Chu kỳ, `SOH`, `Input/Output Wh` tích lũy + bộ lệnh điều khiển `0x0502–0x0505` (Trickle, Timeout, Theme, Beep) |
| **Giao diện & Dark Mode** | Một số thẻ Cloud & A2345 Custom Mode bị nền trắng trên Dark Mode; macOS có mục Remote Gateway thừa | **Sửa sạch Dark Mode** trên Web; gỡ mục Cầu nối Remote Gateway để tab **Đa thiết bị & Cloud** gọn và tập trung hơn |

---

## ✨ Tính năng chính

- **Hỗ trợ trọn bộ 11 dòng Anker Prime:**
  - **Pin dự phòng:** `A110A (300W)`, `A110B (220W)`, `A110G (Wukong)`, `A1340 (250W)`, `A1336 (200W)`, `A1341`
  - **Trạm sạc & Củ sạc GaN / Qi2:** `A2345 (250W Station)`, `A2687 (160W)`, `A91B2 (240W 8-in-1)`, `A1903 (150W Base)`, `A25X7 (Qi2 Wireless)`
- **Giám sát Realtime 1Hz:** Công suất (`W`), điện áp (`V`), dòng (`A`), giao thức (`PD 3.1 / PPS / QC`), `SOH %`, chu kỳ sạc, nhiệt độ lõi, năng lượng phiên (`Wh / mAh`) & xuất `CSV`.
- **Đa thiết bị & Đo Hiệu suất truyền tải:** Chạy song song nhiều máy BLE + Anker Cloud MQTT, so sánh 2 máy tính hiệu suất truyền tải $\eta = (P_{\text{in}} / P_{\text{out}}) \times 100\%$.
- **Điều khiển chuyên biệt & Màn hình chờ:** Tùy chỉnh chế độ sạc, công suất cổng (`Custom W`), màn hình/đèn/chủ đề, tải ảnh/GIF/video `240×240` lên màn hình chờ và xuất **Báo cáo PNG 2x**.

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
