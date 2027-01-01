# Đảo Rồng Tool

Ứng dụng Windows điều khiển giả lập qua ADB hoặc cửa sổ. Xem [hướng dẫn sử dụng](HUONG_DAN_SU_DUNG.md).

## Chạy thử an toàn

1. Giải nén vào thư mục riêng và chọn **Chỉ Auto Lai**.
2. Chọn lại hai mẫu bố mẹ. Có thể nhập số sao 1–99 cho từng thẻ hoặc để trống.
3. Đặt **Rồng lạ** thành **Dừng** hoặc **Cất**. Dùng **Thử đọc rồng** để kiểm tra tên và sao.
4. Kiểm tra trạng thái hóa bụi trước khi chạy. Nhấn **Esc** để dừng.

Bộ lọc theo phiên so sánh độ hiếm, sao và màu ảnh. Hai rồng trông giống nhau vẫn có thể bị nhầm. Khóa rồng cần giữ trong game. Khi tắt bộ lọc, cả rồng có từ trước phiên đều có thể được chọn.

## Phát triển trên Windows

Dùng Python 3.11 trong môi trường ảo riêng.

```powershell
python -m pip install -r requirements.txt ruff
ruff check --select F821,F822,F823 .
python -m unittest discover -s tests -v
python main.py --smoke-test
python main.py
```

Chạy kiểm tra giao diện trên bản sao có cấu hình mặc định. Ứng dụng có thể lưu lại cấu hình khi khởi động. Không đưa cấu hình cá nhân, ảnh game, token hoặc dữ liệu phiên vào commit.

## Phát hành

Nhánh `quality/**` và pull request chạy kiểm thử Windows. Quy trình phát hành trên nhánh chính dùng PyInstaller, kiểm tra khởi động EXE rồi tải ZIP và `version.json` lên GitHub Releases. Tăng `CURRENT_VERSION` trong `updater.py` mỗi lần phát hành. Không dùng lại mã phiên bản đã phát hành.

Ứng dụng kiểm tra bản mới khi mở và mỗi giờ nếu bật tự kiểm tra. Người dùng xác nhận trước khi cài. Từ bản 17.3, manifest mới phải có URL HTTPS và trường `sha256` của ZIP. Mã băm giúp phát hiện tệp sai hoặc hỏng. Sao lưu bản cũ trước khi cập nhật vì chưa có hoàn tác tự động.

Trước khi phát hành, kiểm tra chọn bố mẹ, đọc kết quả, xem trước hóa bụi, dừng khẩn cấp và tải lâu trên giả lập thật. Không thử bán hoặc hóa bụi trên kho có rồng cần giữ.
