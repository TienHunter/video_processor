# Video Processor

Ứng dụng Windows độc lập nhận video hoàn chỉnh, tạo job xử lý bền vững trong SQLite,
sau đó transcript, dịch, tạo phụ đề và xuất video. Lõi Giai đoạn 1–3 đã triển khai.

## Trạng thái Giai đoạn 1

- Cấu hình runtime tại `%LOCALAPPDATA%\VideoProcessor\.env`.
- SQLite riêng, WAL, foreign key, migration phiên bản 1.
- Scanner đệ quy, chờ file ổn định qua ít nhất hai mẫu, bỏ qua file tạm.
- Xác minh video bằng FFprobe trước khi tạo project.
- Chống trùng bằng SHA-256 của đường dẫn tuyệt đối, kích thước và mtime.
- Lưu đủ chín pipeline step; bước `probe` hoàn thành ngay khi ingest.
- Worker state hỗ trợ claim, pause, resume, retry, cancel và recovery khi restart.
- Không đọc/ghi database và không di chuyển/xóa file của YouTube Tracker.

## Trạng thái Giai đoạn 2

- FFmpeg trích audio mono PCM 16 kHz qua artifact an toàn có thể dùng lại.
- Faster-Whisper lưu transcript timestamp vào SQLite và `transcript.json`.
- Có thể tắt hoàn toàn xử lý lời nói/phụ đề để chỉ cắt video, không chạy Whisper hay nhận diện ngôn ngữ.
- CPU mặc định dùng model `small`, compute `int8`; có thể đổi sang GPU bằng cấu hình.
- Adapter dịch theo batch, hiện hỗ trợ Google Cloud Translation v2.
- Xuất SRT/VTT gốc và bản dịch; mỗi bước có checkpoint/retry/recovery.

## Trạng thái Giai đoạn 3

- Thời lượng cắt lấy từ `SEGMENT_TARGET_SECONDS` trong file runtime `.env`.
- Hỗ trợ không cắt, cắt cố định và chọn điểm gần câu cho chế độ smart.
- Cắt chính xác bằng H.264/AAC; đoạn cuối giữ phần thời lượng còn lại.
- Tạo SRT riêng theo từng đoạn và trừ offset timestamp.
- Hỗ trợ `sidecar`, `burn_in`, `both`; video không có lời vẫn được xử lý.
- Lưu trạng thái từng segment và `manifest.json`, có thể tiếp tục sau khi app tắt.

## Chạy thử

1. Đặt `ffmpeg.exe` và `ffprobe.exe` trong `tools\ffmpeg\bin`. App tự tìm hai binary;
   `FFMPEG_PATH`/`FFPROBE_PATH` chỉ dùng để override khi phát triển.
2. Sao chép `.env.example` thành `%LOCALAPPDATA%\VideoProcessor\.env`.
3. Sửa `INPUT_DIRS` (nhiều thư mục phân cách bằng dấu `;`) và `OUTPUT_DIR`.
4. Chạy `python app.py --scan-once` để quét một lần, hoặc `python app.py` để quét liên tục.
5. Chạy `python app.py --process-once` để xử lý một checkpoint đang chờ.
6. Chạy `python app.py --process-all` để xử lý đến khi hàng đợi trống.

Model Whisper được tải lần đầu vào `%LOCALAPPDATA%\VideoProcessor\models`.
Nếu bật dịch, cấu hình `TRANSLATION_PROVIDER=google_v2` và `TRANSLATION_API_KEY`
trong file runtime `.env`. Khi provider là `none`, transcript vẫn chạy nhưng bước dịch
sẽ dừng và báo cấu hình còn thiếu.

## Ứng dụng desktop và đóng gói

- Chạy khi phát triển: `python desktop.py`.
- Build Windows: `powershell -ExecutionPolicy Bypass -File .\build_windows.ps1`.
- Bản phát hành: `dist\VideoProcessor-Windows-x64.zip`.
- Giải nén ZIP và chạy `VideoProcessor\VideoProcessor.exe`.
- Bản phát hành bundle Python, FFmpeg và FFprobe; máy người dùng không cần cài thêm.
- Model Whisper được tải lần đầu và lưu tại `%LOCALAPPDATA%\VideoProcessor\models`.

Scanner cần quan sát file qua nhiều vòng quét. Vì vậy lệnh `--scan-once` chủ yếu dùng chẩn đoán;
chế độ chạy liên tục mới tự ingest sau `FILE_STABLE_SECONDS`.

## Kiểm thử

```powershell
python -m unittest discover -s tests -v
```

Test dùng fake probe và không cần FFmpeg, mạng, API key hoặc source của Tracker.

Với Tracker hiện tại, scanner quét đệ quy `D:\mmo\downloads\<channel_id>\<video>` và
lấy tên thư mục cha trực tiếp của video làm `channel_id`.
