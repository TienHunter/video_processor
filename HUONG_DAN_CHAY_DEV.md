# Hướng dẫn chạy Video Processor trên máy dev

Tài liệu này áp dụng cho Windows và chạy trực tiếp từ source tại
`D:\mmo\video_processor`.

## 1. Yêu cầu

- Windows 10/11 64-bit.
- Python 3.12 64-bit, có `py` hoặc `python` trong `PATH`.
- FFmpeg gồm cả `ffmpeg.exe` và `ffprobe.exe`.
- Kết nối Internet trong lần đầu nếu bật xử lý lời nói, vì Faster-Whisper cần tải model.

Máy dev hiện có FFmpeg tại `C:\ffmpeg\bin`. Có thể dùng trực tiếp đường dẫn này
hoặc chép hai file executable vào `tools\ffmpeg\bin` để đồng thời phục vụ việc build.

## 2. Lấy source và mở PowerShell

```powershell
git clone https://github.com/TienHunter/video_processor.git D:\mmo\video_processor
cd D:\mmo\video_processor
```

Nếu source đã có sẵn thì chỉ cần mở PowerShell tại `D:\mmo\video_processor`.

## 3. Tạo môi trường Python

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -r requirements-build.txt
```

Nếu PowerShell chặn script kích hoạt venv, chạy lệnh sau trong đúng cửa sổ hiện tại
rồi kích hoạt lại:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## 4. Cấu hình FFmpeg và FFprobe

Cách thuận tiện cho máy dev hiện tại là giữ nguyên FFmpeg tại `C:\ffmpeg\bin`.
Trong file cấu hình runtime, đặt đường dẫn tới từng file executable:

```dotenv
FFMPEG_PATH=C:/ffmpeg/bin/ffmpeg.exe
FFPROBE_PATH=C:/ffmpeg/bin/ffprobe.exe
```

Không đặt `FFPROBE_PATH=C:\ffmpeg\bin` nếu muốn cấu hình rõ ràng. Source có hỗ trợ
đường dẫn thư mục, nhưng đường dẫn đầy đủ tới `ffprobe.exe` dễ kiểm tra hơn.

Kiểm tra hai chương trình:

```powershell
& C:\ffmpeg\bin\ffmpeg.exe -version
& C:\ffmpeg\bin\ffprobe.exe -version
```

Để build bản phát hành độc lập, chép hai file vào thư mục bundle:

```powershell
New-Item -ItemType Directory -Force .\tools\ffmpeg\bin
Copy-Item C:\ffmpeg\bin\ffmpeg.exe .\tools\ffmpeg\bin\ffmpeg.exe
Copy-Item C:\ffmpeg\bin\ffprobe.exe .\tools\ffmpeg\bin\ffprobe.exe
```

Các file `.exe` này bị Git bỏ qua và không được push lên repository.

## 5. Tạo cấu hình runtime

Ứng dụng không đọc `.env` trong thư mục source. Cấu hình được lưu riêng tại:

```text
%LOCALAPPDATA%\VideoProcessor\.env
```

Tạo file từ mẫu:

```powershell
New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\VideoProcessor"
Copy-Item .\.env.example "$env:LOCALAPPDATA\VideoProcessor\.env"
notepad "$env:LOCALAPPDATA\VideoProcessor\.env"
```

Cấu hình tối thiểu để test cắt video 30 giây, không xử lý lời nói/phụ đề và không dịch:

```dotenv
INPUT_DIRS=D:/mmo/downloads
OUTPUT_DIR=D:/mmo/processed_videos
AUTO_PROCESS_NEW_FILES=true
SCAN_INTERVAL_SECONDS=15
FILE_STABLE_SECONDS=30
SUBTITLE_ENABLED=false
TRANSLATE_ENABLED=false
SPLIT_ENABLED=true
SEGMENT_TARGET_SECONDS=30
FFMPEG_PATH=C:/ffmpeg/bin/ffmpeg.exe
FFPROBE_PATH=C:/ffmpeg/bin/ffprobe.exe
```

Thư mục nguồn được quét đệ quy theo cấu trúc dự kiến:

```text
D:\mmo\downloads\<channel_id>\<video>.mp4
```

Tên thư mục cha trực tiếp của video được dùng làm `channel_id`. Video đầu ra được
ghi dưới `OUTPUT_DIR`; ứng dụng không ghi video đã cắt trở lại thư mục nguồn.

## 6. Chạy giao diện desktop

```powershell
python desktop.py
```

Trong giao diện:

1. Chọn thư mục video nguồn và thư mục thành phẩm.
2. Chọn có cắt video hay không và nhập số giây mỗi đoạn.
3. Tắt **Xử lý lời nói/phụ đề** nếu chỉ cần cắt video.
4. Tắt **Dịch** nếu chưa dùng Google Cloud Translation.
5. Nhấn lưu cấu hình, sau đó nhấn **Bắt đầu tự động**.

Nút đóng cửa sổ chỉ ẩn ứng dụng xuống system tray. Muốn dừng hẳn, chọn
**Thoát hoàn toàn** từ biểu tượng tray.

## 7. Chạy bằng dòng lệnh

Quét và xử lý liên tục:

```powershell
python app.py
```

Các lệnh chẩn đoán:

```powershell
python app.py --scan-once
python app.py --process-once
python app.py --process-all
```

Scanner cần thấy file không thay đổi trong `FILE_STABLE_SECONDS` và qua nhiều vòng
quét. Vì vậy `--scan-once` có thể chưa tạo job ngay; dùng chế độ liên tục để test
đúng luồng tự động.

## 8. Chạy test

```powershell
python -m unittest discover -s tests -v
```

Test tự động không cần FFmpeg, API dịch hoặc database của YouTube Tracker.

## 9. Build ứng dụng Windows

Trước khi build, bảo đảm `.venv` đã cài cả hai file requirements và có:

```text
tools\ffmpeg\bin\ffmpeg.exe
tools\ffmpeg\bin\ffprobe.exe
```

Sau đó chạy:

```powershell
powershell -ExecutionPolicy Bypass -File .\build_windows.ps1
```

Kết quả phát hành:

```text
dist\VideoProcessor-Windows-x64.zip
```

Người dùng cuối chỉ cần giải nén ZIP và chạy `VideoProcessor\VideoProcessor.exe`;
không cần cài Python hay FFmpeg riêng.

## 10. Dữ liệu dev và xử lý lỗi

Dữ liệu runtime nằm tại `%LOCALAPPDATA%\VideoProcessor`:

- `.env`: cấu hình.
- `video_processor.db`: SQLite chứa project/job/checkpoint.
- `logs`: log ứng dụng.
- `models`: model Whisper được tải ở lần dùng đầu.
- `cache`: dữ liệu trung gian.

Khi cần chẩn đoán, kiểm tra file log mới nhất trong thư mục `logs`. Không dùng hoặc
sửa database của `D:\mmo\youtube_tracker`; Video Processor sử dụng SQLite riêng.
