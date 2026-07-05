# Luồng xử lý video

Tài liệu này mô tả các bước Video Processor thực hiện sau khi nhận được một video mới.

## 1. Phát hiện video nguồn

1. Ứng dụng quét đệ quy các thư mục được cấu hình trong `INPUT_DIRS`.
2. Video có thể nằm trực tiếp trong thư mục nguồn hoặc trong thư mục con `channel_id`.
3. Các định dạng được hỗ trợ mặc định: `.mp4`, `.mkv`, `.webm`, `.mov`.
4. Ứng dụng bỏ qua file tạm như `.part`, `.ytdl`, `.tmp`.
5. Tên file không bắt buộc phải là YouTube ID.

Ví dụ:

```text
D:\mmo\downloads\UCxxxxxxxx\CJAiJO9DDns.mp4
D:\mmo\downloads\UCxxxxxxxx\Tên video [CJAiJO9DDns].mp4
D:\mmo\downloads\video_mau.mp4
```

## 2. Chờ file tải hoặc sao chép hoàn tất

Ứng dụng chưa xử lý video ngay khi vừa nhìn thấy file. Scanner kiểm tra:

1. Kích thước file không thay đổi qua ít nhất hai lần quét.
2. Thời gian sửa đổi không thay đổi.
3. File đã ổn định đủ `FILE_STABLE_SECONDS`, mặc định 30 giây.
4. FFprobe đọc được duration và tìm thấy video stream hợp lệ.

Cơ chế này tránh xử lý video khi YouTube Tracker hoặc người dùng vẫn đang ghi file.

## 3. Tạo project xử lý

Sau khi video ổn định, ứng dụng:

1. Tạo `source_key` từ đường dẫn tuyệt đối, kích thước và thời gian sửa đổi.
2. Kiểm tra SQLite để không tạo job trùng.
3. Đọc YouTube ID từ tên file nếu có. Nếu không có, ứng dụng dùng mã hash riêng.
4. Lấy `channel_id` từ tên thư mục cha trực tiếp của video.
5. Sao chép các lựa chọn cấu hình hiện tại vào project, gồm:
   - Có cắt video hay không.
   - Thời lượng mục tiêu, ví dụ 30 giây.
   - Có dịch hay không.
   - Ngôn ngữ đích.
   - Chế độ phụ đề.
   - Thư mục thành phẩm.
6. Tạo chín checkpoint trong SQLite để hỗ trợ retry và resume.

Video nguồn không bị di chuyển, sửa hoặc xóa.

## 4. Kiểm tra tùy chọn xử lý phụ đề

Nếu `SUBTITLE_ENABLED=false`, ứng dụng bỏ qua toàn bộ bước trích âm thanh, Whisper,
nhận diện ngôn ngữ, dịch và tạo/nhúng phụ đề. Pipeline chuyển thẳng tới lập kế hoạch
cắt; thành phẩm nằm trong thư mục `segments`.

Nếu `SUBTITLE_ENABLED=true`, ứng dụng tiếp tục các bước dưới đây.

## 5. Trích xuất âm thanh

FFmpeg trích âm thanh từ toàn bộ video thành:

```text
audio.wav
```

Thông số âm thanh dùng cho nhận dạng:

- Một kênh âm thanh (mono).
- Tần số lấy mẫu 16 kHz.
- PCM 16-bit.

Artifact hợp lệ đã tồn tại sẽ được sử dụng lại khi ứng dụng khởi động lại.

## 5. Nhận dạng lời nói

Faster-Whisper xử lý toàn bộ audio trước khi video được cắt:

1. Tự nhận diện ngôn ngữ nguồn khi cấu hình là `auto`.
2. Tạo các câu có `start_ms` và `end_ms`.
3. Lưu transcript vào SQLite.
4. Đồng thời tạo `transcript.json` để kiểm tra hoặc sử dụng lại.

Máy CPU mặc định dùng:

```text
WHISPER_MODEL=small
WHISPER_DEVICE=cpu
WHISPER_COMPUTE_TYPE=int8
```

Nếu video không có lời nói, transcript có thể không có cue. Video vẫn tiếp tục được cắt.

## 6. Dịch phụ đề (tùy chọn)

Nếu người dùng bật **Dịch phụ đề**:

1. Ứng dụng gửi transcript theo từng batch tới provider đã cấu hình.
2. Thứ tự câu và timestamp gốc được giữ nguyên.
3. Transcript gốc không bị thay đổi.
4. Bản dịch được lưu riêng trong `translated_text`.

Nếu tắt dịch, bước này được bỏ qua. Hiện tại cấu hình mặc định là:

```text
TRANSLATE_ENABLED=false
```

## 7. Tạo phụ đề toàn bộ video

Ứng dụng tạo phụ đề gốc dưới hai định dạng:

```text
subtitles\original.srt
subtitles\original.vtt
```

Nếu bật dịch, ứng dụng tạo thêm:

```text
subtitles\translated.vi.srt
subtitles\translated.vi.vtt
```

## 8. Lập kế hoạch cắt

Thời lượng mục tiêu được lấy từ cấu hình tại thời điểm tạo job:

```text
SEGMENT_TARGET_SECONDS=30
```

Các chế độ được hỗ trợ:

- **Không cắt:** tạo một đoạn bằng toàn bộ video.
- **Cắt cố định:** mỗi đoạn dài gần đúng số giây cấu hình; đoạn cuối giữ phần còn lại.
- **Smart:** ưu tiên điểm kết thúc câu gần thời lượng mục tiêu.

Ví dụ video dài 78 giây với mục tiêu 30 giây:

```text
Đoạn 1: 00:00 → 00:30
Đoạn 2: 00:30 → 01:00
Đoạn 3: 01:00 → 01:18
```

Danh sách đoạn được lưu vào SQLite và `segments.json`.

## 9. Cắt video

FFmpeg cắt từng đoạn bằng H.264/AAC để ưu tiên timestamp chính xác và đồng bộ hình/tiếng.

Video chưa chèn phụ đề được lưu tại:

```text
segments\001_00-00-00_00-00-30.mp4
segments\002_00-00-30_00-01-00.mp4
```

Mỗi segment có trạng thái riêng trong SQLite. Nếu ứng dụng bị tắt, các đoạn hợp lệ đã tạo không cần xử lý lại.

## 10. Điều chỉnh phụ đề theo từng đoạn

Với mỗi segment, ứng dụng:

1. Chọn các cue giao với khoảng thời gian của đoạn.
2. Cắt cue tại biên segment nếu cần.
3. Trừ `segment.start_ms` khỏi timestamp.
4. Tạo file SRT riêng cho đoạn.

Ví dụ câu gốc ở giây 35 sẽ bắt đầu tại giây 5 trong segment bắt đầu từ giây 30.

Phụ đề từng đoạn nằm tại:

```text
segment_subtitles\001.srt
segment_subtitles\002.srt
```

## 11. Render thành phẩm

Tùy `SUBTITLE_MODE`:

- `sidecar`: giữ video đã cắt và phụ đề rời.
- `burn_in`: chèn cứng phụ đề vào video.
- `both`: giữ cả phụ đề rời và video chèn phụ đề.

Video đã chèn phụ đề được lưu tại:

```text
rendered\001_subtitled.mp4
rendered\002_subtitled.mp4
```

Nếu segment không có cue, ứng dụng vẫn tạo video thành phẩm mà không chèn phụ đề rỗng.

## 12. Hoàn tất project

Sau khi mọi segment hoàn thành, ứng dụng:

1. Tạo `manifest.json` chứa danh sách segment và đường dẫn artifact.
2. Đánh dấu project là `completed`.
3. Hiển thị tiến độ 100% trên giao diện.
4. Cho phép người dùng mở thư mục thành phẩm.

## 13. Cấu trúc output

```text
OUTPUT_DIR\
└── <channel_id hoặc unknown>\
    └── <video_id hoặc source_hash>\
        ├── artifacts\
        │   ├── audio.wav
        │   └── transcript.json
        ├── subtitles\
        │   ├── original.srt
        │   └── original.vtt
        ├── segment_subtitles\
        │   ├── 001.srt
        │   └── 002.srt
        ├── segments\
        │   ├── 001_00-00-00_00-00-30.mp4
        │   └── 002_00-00-30_00-01-00.mp4
        ├── rendered\
        │   ├── 001_subtitled.mp4
        │   └── 002_subtitled.mp4
        ├── segments.json
        └── manifest.json
```

## 14. Xử lý lỗi và khôi phục

- Mỗi công đoạn lưu trạng thái vào SQLite.
- Lỗi tạm thời được retry theo exponential backoff.
- Người dùng có thể tạm dừng, tiếp tục hoặc thử lại job từ giao diện.
- Khi ứng dụng mở lại, job đang xử lý dở được đưa về hàng đợi an toàn.
- Artifact hợp lệ đã tồn tại được sử dụng lại.
- Video nguồn và database của YouTube Tracker không bị sửa.

## 15. Tóm tắt luồng

```text
Video xuất hiện trong thư mục nguồn
        ↓
Chờ file ổn định
        ↓
FFprobe kiểm tra video
        ↓
Tạo project và chống trùng
        ↓
Trích audio mono 16 kHz
        ↓
Whisper tạo transcript có timestamp
        ↓
Dịch transcript nếu được bật
        ↓
Tạo SRT/VTT
        ↓
Lập danh sách đoạn theo cấu hình
        ↓
FFmpeg cắt video
        ↓
Điều chỉnh phụ đề theo offset
        ↓
Render video thành phẩm
        ↓
Tạo manifest và hoàn tất
```
