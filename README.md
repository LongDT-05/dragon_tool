# Đảo Rồng Tool

Ứng dụng Windows điều khiển giả lập qua ADB hoặc cửa sổ. Xem [hướng dẫn sử dụng](HUONG_DAN_SU_DUNG.md).

## 18.1 Preview · Quản lý túi rồng

Trên LDPlayer 1280×720 với túi 7 trang, mở **Túi chứa rồng** ở đảo trứng. Chọn một thiết bị ADB và nhấn **Quét túi rồng** để kiểm tra riêng. Tool lật trang, kiểm tra hai ảnh trùng nhau mỗi trang và quay về trang đầu. Không thao tác trong game khi đang quét.

Để tự dừng, bật **Cất tất cả** và **Chừa 2 ô (ADB)**. Mở sẵn thẻ rồng trước khi nhấn **Bắt đầu**. Mỗi phiên quét mới, bỏ qua ô khóa và trừ một ô ngay khi gửi lệnh lai. Giới hạn lượt đã đặt vẫn áp dụng nếu thấp hơn. Số trống khi chạy là ước tính, không đổi tài khoản hoặc tự thêm rồng trong phiên. Nếu không nhận diện được túi, phiên dừng trước khi lai. Sau khi thay đổi túi, mở lại thẻ rồng và bắt đầu phiên mới.

## 18.0 Preview

Chọn Chạy Ngầm ADB và đúng một thiết bị khi bot đang dừng. Bấm **Đọc màn hình ADB** để đo độ trễ trung vị của ba ảnh và nhận diện nút trên ảnh cuối. Chế độ này không chạm vào game. Lệnh `DaoRong_tool.exe --inspect-adb` yêu cầu đúng một thiết bị đang kết nối và ghi báo cáo vào `adb-diagnostic.json` cạnh EXE.

Bảng phiên hiển thị thời gian, số lệnh lai, số lần phục hồi và số bot chạy. Giới hạn lượt áp dụng riêng từng bot. Một lệnh được tính ngay trước khi gửi, kể cả khi giả lập mất phản hồi. Nếu hết lượt, kiểm tra kết quả trong game trước khi dừng và tạo phiên mới. Thay đổi cấu hình áp dụng cho phiên kế tiếp.

## Chạy thử an toàn

Khi bot đang dừng, bật **Cất tất cả** trên trang Điều khiển. Tool chuyển sang **Chỉ Auto Lai**, bỏ qua luật bán, chúc phúc và hành động mặc định. Khi túi đầy, bot tạm dừng. Tắt công tắc để dùng lại luật phân loại.

Để kiểm tra cặp bố mẹ trên bảng lai đang trống, tắt ứng dụng rồi thêm `"review_before_breed": true` vào `config.json`. Chọn **Chỉ Auto Lai** và để rồng lạ ở **Dừng**. Sau khi xác minh hai ô bố mẹ, bot dừng trước nút Lai để bạn đọc chi phí. Tùy chọn này chỉ chặn lệnh lai mới, không tự kiểm tra giá và không ngăn các thao tác với kết quả có sẵn. Đặt lại thành `false` để chạy bình thường.

1. Giải nén vào thư mục riêng và chọn **Chỉ Auto Lai**.
2. Chọn lại hai mẫu bố mẹ. Có thể nhập số sao 1–99 cho từng thẻ hoặc để trống.
3. Đặt **Rồng lạ** thành **Dừng** hoặc **Cất**. Dùng **Thử đọc rồng** để kiểm tra tên và sao.
4. Kiểm tra trạng thái hóa bụi trước khi chạy. Nhấn **Esc** để dừng.

Bộ lọc theo phiên so sánh độ hiếm, sao và màu ảnh. Hai rồng trông giống nhau vẫn có thể bị nhầm. Khóa rồng cần giữ trong game. Khi tắt bộ lọc, cả rồng có từ trước phiên đều có thể được chọn.

## LDPlayer 9 và máy ít RAM

- Bắt đầu với một giả lập. Trong Cài đặt nâng cao, bật **Tiết kiệm CPU** để thu hẹp vùng tìm một số nút trên ADB 16:9. Nếu giao diện game khác hoặc khó tìm nút, tắt tùy chọn và khởi động lại phiên bot.
- Lần quét đầu mặc định chọn thiết bị đầu tiên. Nếu RAM trống dưới 1,5 GiB và bạn chọn chạy nhiều thiết bị, ứng dụng hỏi lại. Đây là mức cảnh báo, không phải giới hạn giấy phép.
- Khi mất hình ADB, ứng dụng chờ lần lượt 2, 4, 8, 16 và 30 giây giữa các lần thử. Thời gian chụp ảnh tính riêng. Hết lượt sẽ tạm dừng. Khi đang xử lý kết quả hoặc hóa bụi, ứng dụng tạm dừng để bạn kiểm tra trước khi tiếp tục.
- Lệnh chạm đã gửi nhưng không có phản hồi sẽ không tự gửi lại. Tính năng theo dõi hình đứng yên không phát hiện được mọi lỗi mạng, nhất là khi game vẫn có hiệu ứng chuyển động.
- Hai rồng cùng hình có thể khác số sao. Hãy nhập số sao cho từng bố mẹ và kiểm tra lại ảnh khi thay đổi độ phân giải.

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

Ứng dụng kiểm tra bản mới khi mở và mỗi giờ nếu bật tự kiểm tra. Người dùng xác nhận trước khi cài. Từ bản 17.3, manifest mới phải có URL HTTPS và trường `sha256` của ZIP. Mã băm giúp phát hiện tệp sai hoặc hỏng. Từ bản 17.3.1, trình cập nhật giữ bản cũ trong lúc thay tệp và kiểm tra khởi động. Để nhận trình cập nhật độc lập lần đầu, cài bản đầy đủ có `_internal/UpdateAgent.exe`. Bản vá nhẹ chỉ dùng sau khi đã có thành phần này.

### Khi cập nhật gặp lỗi

- Lỗi chép tệp, lỗi kiểm tra khởi động hoặc lỗi tạo tiến trình sẽ kích hoạt hoàn tác. Mở `update-error.log` để xem nguyên nhân.
- Nếu còn thư mục `.daorong-update` sau khi bị mất điện hoặc có tệp bị khóa, hãy giữ nguyên thư mục đó. Lần cập nhật kế tiếp sẽ bị chặn để tránh ghi đè dữ liệu khôi phục. Bản cũ của những tệp đã thay nằm trong `.daorong-update/old`.
- Tính năng này không phát hiện lỗi sau khi ứng dụng đã khởi động thành công. Vẫn nên lưu bản sao cấu hình và ảnh mẫu ở nơi riêng trước khi nâng cấp.
- Bản 17.2 dùng trình cài cũ cho lần nâng cấp đầu tiên. Khả năng khôi phục chỉ áp dụng cho các lần cập nhật do bản 17.3.1 trở đi thực hiện.

Trước khi phát hành, kiểm tra chọn bố mẹ, đọc kết quả, xem trước hóa bụi, dừng khẩn cấp và tải lâu trên giả lập thật. Không thử bán hoặc hóa bụi trên kho có rồng cần giữ.
