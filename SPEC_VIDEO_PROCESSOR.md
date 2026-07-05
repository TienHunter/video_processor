# ĐẶC TẢ THI CÔNG — VIDEO PROCESSOR

**Phiên bản:** 1.0  
**Ngày:** 03/07/2026  
**Vị trí project dự kiến:** `D:\mmo\video_processor`  
**Project liên quan:** `D:\mmo\youtube_tracker`

## 1. Mục tiêu

Xây dựng ứng dụng desktop độc lập để tiếp nhận video đã tải bởi YouTube Tracker, cắt video thành các đoạn nhỏ, nhận dạng lời nói, dịch, tạo phụ đề và xuất video thành phẩm.

Người dùng phổ thông chỉ cần mở ứng dụng, cấu hình lần đầu và thao tác trên giao diện; không phải cài Python, Node.js, FFmpeg hay mô hình bằng tay.

## 2. Phạm vi phiên bản đầu

### 2.1. Có trong phạm vi

- Theo dõi một hoặc nhiều thư mục đầu vào.
- Tự phát hiện file video mới đã ghi hoàn tất.
- Cho phép nhập file thủ công.
- Tạo project xử lý cho từng video.
- Cắt theo khoảng thời gian cố định hoặc theo khoảng lặng/câu nói.
- Trích xuất âm thanh bằng FFmpeg.
- Nhận dạng giọng nói và tạo transcript có timestamp.
- Dịch transcript sang ngôn ngữ đích.
- Sinh phụ đề `.srt` và `.vtt`.
- Xuất video theo hai kiểu: phụ đề rời và phụ đề chèn cứng vào hình.
- Theo dõi tiến độ, lỗi, retry, hủy và chạy lại từng công đoạn.
- Lưu lịch sử project trong SQLite.
- Giao diện desktop tiếng Việt, có màn hình cấu hình và dashboard.
- Đóng gói Windows x64 thành ứng dụng tự chạy.

### 2.2. Chưa làm trong phiên bản đầu

- Upload tự động lên YouTube/TikTok/Facebook.
- Dịch hoặc lồng tiếng bằng giọng nói tổng hợp.
- Biên tập timeline nhiều lớp như Premiere/CapCut.
- Chạy phân tán trên nhiều máy.
- Nhiều người dùng và phân quyền.

## 3. Nguyên tắc kiến trúc

`video_processor` nằm ngang cấp với `youtube_tracker`:

```text
D:\mmo\
├── youtube_tracker\
├── video_processor\
└── downloads\
```

Hai ứng dụng độc lập về source code, môi trường Python, SQLite, cấu hình và gói phát hành. Không import trực tiếp module Python của nhau và không ghi vào database của nhau.

Tích hợp mặc định qua filesystem:

- Tracker tải xong video vào `DOWNLOAD_DIR\<channel_id>\<title> [<video_id>].mp4`.
- Processor theo dõi `INPUT_DIRS` và chỉ nhận file đã ổn định.
- Processor lấy `video_id` từ phần `[<video_id>]` nếu có.
- Processor dùng database riêng để quản lý toàn bộ pipeline.

Không dùng database của Tracker làm hàng đợi vì có thể gây khóa SQLite, phụ thuộc schema và khó nâng cấp độc lập. Một adapter chỉ đọc database Tracker có thể bổ sung về sau, nhưng không phải điều kiện vận hành.

## 4. Tổng quan luồng

```text
YouTube Tracker tải xong
        │
        ▼
Thư mục đầu vào (video hoàn chỉnh)
        │
        ▼
Scanner kiểm tra file ổn định + chống trùng
        │
        ▼
Tạo Processing Project
        │
        ├── Probe metadata bằng FFprobe
        ├── Trích xuất/chuẩn hóa audio
        ├── Speech-to-Text có timestamp
        ├── Chuẩn hóa và chia câu phụ đề
        ├── Dịch sang ngôn ngữ đích
        ├── Sinh SRT/VTT
        ├── Lập danh sách đoạn cắt
        ├── Cắt video
        └── Chèn phụ đề (nếu bật)
        │
        ▼
Output + báo cáo hoàn thành trên Dashboard
```

Mỗi bước phải ghi trạng thái vào SQLite. Khi ứng dụng tắt hoặc máy khởi động lại, worker tiếp tục từ bước chưa hoàn thành thay vì chạy lại toàn bộ.

## 5. Chế độ xử lý

### 5.1. Chế độ cắt

1. **Không cắt:** xử lý toàn bộ video, chỉ tạo/dịch/chèn phụ đề.
2. **Thời lượng cố định:** ví dụ mỗi đoạn 60 giây; đoạn cuối giữ phần còn lại.
3. **Theo câu/khoảng lặng:** ưu tiên điểm ngắt câu gần thời lượng mục tiêu, trong giới hạn tối thiểu/tối đa.
4. **Mốc thủ công:** người dùng nhập hoặc chỉnh danh sách `start/end` trước khi xuất.

Mặc định đề xuất: theo câu/khoảng lặng, mục tiêu 60 giây, tối thiểu 30 giây, tối đa 90 giây.

### 5.2. Chế độ phụ đề

- `sidecar`: xuất `.srt`/`.vtt`, không encode lại video nếu không cần.
- `burn_in`: chèn cứng phụ đề bằng FFmpeg.
- `both`: xuất cả phụ đề rời và video đã chèn.

### 5.3. Nhà cung cấp AI

Thiết kế interface để có thể đổi provider:

```python
class Transcriber:
    def transcribe(audio_path, language=None) -> Transcript: ...

class Translator:
    def translate(cues, source_language, target_language) -> list[TranslatedCue]: ...
```

Nên triển khai theo thứ tự:

- STT local: `faster-whisper` (không cần API key, nhưng gói model lớn).
- Dịch cloud: provider cấu hình qua API key.
- Dịch local là tùy chọn giai đoạn sau.

Không hard-code một dịch vụ vào pipeline. API key phải được lưu trong file cấu hình người dùng, không commit vào Git và không ghi ra log.

## 6. Cấu trúc thư mục project

```text
video_processor\
├── app.py
├── desktop.py
├── config.py
├── db.py
├── schema.sql
├── requirements.txt
├── requirements-build.txt
├── .env.example
├── README.md
├── video_processor.spec
├── build_windows.ps1
├── core\
│   ├── scanner.py
│   ├── project_service.py
│   ├── worker.py
│   ├── pipeline.py
│   ├── media_probe.py
│   ├── audio_extractor.py
│   ├── transcriber.py
│   ├── translator.py
│   ├── subtitle_builder.py
│   ├── segmenter.py
│   ├── renderer.py
│   └── cleanup.py
├── providers\
│   ├── base.py
│   ├── faster_whisper_provider.py
│   └── translation_provider.py
├── ui\
│   ├── server.py
│   ├── templates\
│   └── static\
└── tests\
    ├── fixtures\
    ├── test_scanner.py
    ├── test_segmenter.py
    ├── test_subtitles.py
    └── test_pipeline.py
```

Dữ liệu runtime của bản desktop nên đặt tại:

```text
%LOCALAPPDATA%\VideoProcessor\
├── .env
├── video_processor.db
├── logs\
├── cache\
└── models\
```

Không lưu database, API key hoặc model trong thư mục cài đặt chương trình.

## 7. Cấu trúc output

```text
OUTPUT_DIR\
└── <channel_id hoặc unknown>\
    └── <video_id hoặc project_id>\
        ├── source.json
        ├── transcript.json
        ├── subtitles\
        │   ├── original.srt
        │   ├── translated.vi.srt
        │   └── translated.vi.vtt
        ├── segments\
        │   ├── 001_00-00-00_00-01-00.mp4
        │   └── 002_00-01-00_00-02-00.mp4
        └── rendered\
            ├── 001_subtitled.mp4
            └── 002_subtitled.mp4
```

Tên file phải được làm sạch ký tự không hợp lệ trên Windows. Không ghi đè output cũ; lần chạy lại tạo revision hoặc yêu cầu người dùng xác nhận.

## 8. Schema SQLite đề xuất

### 8.1. `processing_projects`

```sql
CREATE TABLE processing_projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_key TEXT NOT NULL UNIQUE,
    youtube_video_id TEXT NULL,
    channel_id TEXT NULL,
    title TEXT NULL,
    source_path TEXT NOT NULL,
    source_size INTEGER NOT NULL,
    source_mtime REAL NOT NULL,
    duration_ms INTEGER NULL,
    source_language TEXT NULL,
    target_language TEXT NOT NULL DEFAULT 'vi',
    cut_mode TEXT NOT NULL DEFAULT 'smart',
    subtitle_mode TEXT NOT NULL DEFAULT 'both',
    status TEXT NOT NULL DEFAULT 'queued',
    current_step TEXT NULL,
    progress_percent REAL NOT NULL DEFAULT 0,
    error_message TEXT NULL,
    retry_count INTEGER NOT NULL DEFAULT 0,
    next_attempt_at DATETIME NULL,
    output_dir TEXT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    started_at DATETIME NULL,
    completed_at DATETIME NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

`source_key` mặc định là SHA-256 của `absolute_path + size + mtime`; không hash toàn bộ file lớn trong vòng quét đầu tiên.

### 8.2. `pipeline_steps`

```sql
CREATE TABLE pipeline_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    step_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    progress_percent REAL NOT NULL DEFAULT 0,
    artifact_path TEXT NULL,
    error_message TEXT NULL,
    started_at DATETIME NULL,
    completed_at DATETIME NULL,
    UNIQUE(project_id, step_name),
    FOREIGN KEY(project_id) REFERENCES processing_projects(id) ON DELETE CASCADE
);
```

Tên bước chuẩn: `probe`, `extract_audio`, `transcribe`, `translate`, `build_subtitles`, `plan_segments`, `cut`, `render`, `finalize`.

### 8.3. `transcript_cues`

```sql
CREATE TABLE transcript_cues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    cue_index INTEGER NOT NULL,
    start_ms INTEGER NOT NULL,
    end_ms INTEGER NOT NULL,
    original_text TEXT NOT NULL,
    translated_text TEXT NULL,
    confidence REAL NULL,
    UNIQUE(project_id, cue_index),
    FOREIGN KEY(project_id) REFERENCES processing_projects(id) ON DELETE CASCADE
);
```

### 8.4. `video_segments`

```sql
CREATE TABLE video_segments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    segment_index INTEGER NOT NULL,
    start_ms INTEGER NOT NULL,
    end_ms INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    raw_path TEXT NULL,
    rendered_path TEXT NULL,
    error_message TEXT NULL,
    UNIQUE(project_id, segment_index),
    FOREIGN KEY(project_id) REFERENCES processing_projects(id) ON DELETE CASCADE
);
```

Tạo index cho `processing_projects(status, next_attempt_at, created_at)` và các foreign key.

## 9. Trạng thái và quy tắc retry

Trạng thái project:

- `queued`: chờ worker.
- `processing`: đang chạy.
- `paused`: người dùng tạm dừng.
- `completed`: mọi output yêu cầu đã hoàn thành.
- `completed_with_warnings`: có output nhưng một phần phụ không thành công.
- `retry_wait`: lỗi tạm thời và đang chờ retry.
- `failed`: hết retry hoặc lỗi không thể phục hồi.
- `cancelled`: người dùng hủy.

Quy tắc:

- Mỗi công đoạn phải idempotent: artifact hợp lệ đã tồn tại thì dùng lại.
- Lỗi mạng/API dùng exponential backoff.
- File nguồn mất hoặc FFprobe không đọc được là lỗi cần người dùng xử lý.
- Không tăng retry khi người dùng chủ động pause/cancel.
- Khi khởi động, project đang `processing` nhưng không có worker phải được đưa về `queued` hoặc `retry_wait`.

## 10. Phát hiện file an toàn

Scanner chạy theo interval cấu hình và chỉ nhận extension cho phép (`.mp4`, `.mkv`, `.webm`, `.mov`). Một file được coi là hoàn chỉnh khi:

1. Không có hậu tố tạm như `.part`, `.ytdl`, `.tmp`.
2. Kích thước và thời gian sửa đổi không đổi qua ít nhất hai lần kiểm tra.
3. Khoảng ổn định đạt `FILE_STABLE_SECONDS` (mặc định 30 giây).
4. FFprobe đọc được duration và stream video.
5. `source_key` chưa tồn tại.

Scanner không di chuyển hoặc xóa file nguồn của Tracker.

## 11. Quy tắc transcript, dịch và phụ đề

- Timestamp nội bộ dùng integer milliseconds.
- Tự nhận diện ngôn ngữ nếu người dùng chọn `auto`.
- Giữ transcript gốc bất biến; bản dịch nằm trường riêng.
- Batch dịch theo giới hạn provider nhưng phải giữ mapping cue chính xác.
- Nếu dịch lỗi một batch, retry riêng batch đó.
- Chuẩn hóa phụ đề: tối đa hai dòng, tránh dòng quá dài, không để cue chồng thời gian.
- Khi cắt video, subtitle của mỗi đoạn phải trừ offset `segment.start_ms`.
- Escape nội dung đúng chuẩn khi dùng FFmpeg subtitle filter.
- Font chèn cứng phải được bundle hoặc cho chọn; hỗ trợ đầy đủ dấu tiếng Việt.

## 12. Giao diện desktop

### 12.1. Cấu hình lần đầu

Hiển thị tiếng Việt, có giải thích ngắn cho từng tham số:

- Thư mục video đầu vào.
- Thư mục thành phẩm.
- Ngôn ngữ nguồn (`auto` mặc định).
- Ngôn ngữ dịch.
- Chế độ cắt.
- Thời lượng mục tiêu/tối thiểu/tối đa.
- Chế độ phụ đề.
- Provider nhận dạng và model.
- Provider dịch và API key.
- Số tác vụ chạy đồng thời.
- Interval quét file và thời gian xác nhận file ổn định.
- Tùy chọn tự động xử lý file mới.

Lưu cấu hình vào `%LOCALAPPDATA%\VideoProcessor\.env`; lần mở sau dùng giá trị gần nhất và luôn có nút **Chỉnh sửa cấu hình**.

### 12.2. Dashboard

- Tổng số project: chờ, đang chạy, hoàn thành, lỗi.
- Danh sách project: tiêu đề, nguồn, công đoạn, tiến độ, ngôn ngữ, thời điểm.
- Chi tiết các bước và lỗi gần nhất.
- Các nút: thêm video, bắt đầu, pause, tiếp tục, retry, hủy, mở thư mục output.
- Trang xem/chỉnh các đoạn cắt trước khi render.
- Trang xem transcript song ngữ và sửa câu dịch trước khi xuất lại.

Không khóa UI trong lúc FFmpeg hoặc AI chạy; mọi tác vụ nặng chạy ở worker thread/process.

## 13. `.env.example`

```dotenv
INPUT_DIRS=D:/mmo/dowloads
OUTPUT_DIR=D:/mmo/processed_videos
AUTO_PROCESS_NEW_FILES=true
SCAN_INTERVAL_SECONDS=15
FILE_STABLE_SECONDS=30
SUPPORTED_EXTENSIONS=.mp4,.mkv,.webm,.mov

SOURCE_LANGUAGE=auto
TARGET_LANGUAGE=vi
TRANSCRIBER_PROVIDER=faster_whisper
WHISPER_MODEL=small
WHISPER_DEVICE=auto
WHISPER_COMPUTE_TYPE=auto

TRANSLATOR_PROVIDER=
TRANSLATOR_API_KEY=
TRANSLATION_BATCH_SIZE=20

CUT_MODE=smart
SEGMENT_TARGET_SECONDS=60
SEGMENT_MIN_SECONDS=30
SEGMENT_MAX_SECONDS=90
SILENCE_MIN_MILLISECONDS=500

SUBTITLE_MODE=both
SUBTITLE_FORMATS=srt,vtt
SUBTITLE_FONT_NAME=Noto Sans
SUBTITLE_FONT_SIZE=20

MAX_CONCURRENT_JOBS=1
MAX_STEP_RETRIES=3
RETRY_BASE_SECONDS=30
DELETE_TEMP_FILES=true
LOCAL_PORT=8100
LOG_LEVEL=INFO
```

API key thực tế không được đặt trong `.env.example`.

## 14. Tích hợp cụ thể với YouTube Tracker hiện tại

Tracker hiện lưu video theo mẫu:

```text
DOWNLOAD_DIR\%(channel_id)s\%(title).180B [%(id)s].%(ext)s
```

Processor cần:

- Mặc định `INPUT_DIRS` trỏ tới `DOWNLOAD_DIR` của Tracker (`D:\mmo\dowloads` ở máy hiện tại).
- Quét đệ quy thư mục con channel.
- Regex lấy ID: `\[([A-Za-z0-9_-]{11})\]` ở cuối stem nếu có.
- Suy ra `channel_id` từ tên thư mục cha trực tiếp.
- Không phụ thuộc việc Tracker đang chạy.
- Không xử lý file khi yt-dlp còn ghi `.part` hoặc khi file chưa ổn định.

Tích hợp nâng cao sau MVP có thể dùng một manifest JSON cạnh video hoặc localhost API. Nếu làm API, Tracker chỉ phát sự kiện `video.downloaded`; Processor vẫn phải có scanner fallback để không mất job khi một ứng dụng tắt.

## 15. Đóng gói Windows

- Dùng PyInstaller one-directory trước; chỉ cân nhắc one-file sau khi ổn định.
- Bundle FFmpeg/FFprobe, font phụ đề và thư viện runtime cần thiết.
- Model Whisper không bắt buộc nhét vào gói chính: cho tải lần đầu, hiển thị dung lượng và tiến độ; lưu tại `%LOCALAPPDATA%\VideoProcessor\models`.
- Nếu phát hành bản offline hoàn toàn, tạo gói riêng có model.
- Ghi crash log vào `%LOCALAPPDATA%\VideoProcessor\logs`.
- Không yêu cầu Python hoặc FFmpeg tồn tại trên máy người dùng.

## 16. Bảo mật và dữ liệu

- API key không xuất hiện trong log, dashboard HTML hoặc thông báo lỗi đầy đủ.
- Chỉ bind dashboard vào `127.0.0.1` theo mặc định.
- Kiểm tra đường dẫn output để ngăn ghi ra ngoài thư mục cấu hình ngoài ý muốn.
- Không xóa source tự động trong MVP.
- Cảnh báo rõ nếu dùng cloud: audio/transcript có thể được gửi tới bên thứ ba.
- Thêm nút xóa cache và dữ liệu trung gian theo từng project.

## 17. Kế hoạch triển khai

### Giai đoạn 1 — Nền tảng và ingest

- Scaffold project, config, logging, SQLite/migration.
- Scanner đệ quy, kiểm tra file ổn định, chống trùng.
- FFprobe metadata và tạo project.
- Worker có pause/resume/retry/recovery.
- Test với video ngắn và file `.part` giả lập.

**Điều kiện nghiệm thu:** file Tracker tải xong tự xuất hiện đúng một lần trong database; restart không mất trạng thái.

### Giai đoạn 2 — Transcript và dịch

- Trích audio chuẩn mono 16 kHz cho STT.
- Interface provider và `faster-whisper`.
- Lưu cue timestamp vào SQLite/JSON.
- Provider dịch, batching, retry, bảo toàn mapping.
- Xuất SRT/VTT gốc và dịch.

**Điều kiện nghiệm thu:** video mẫu tạo transcript và phụ đề dịch đồng bộ; có thể chạy lại riêng bước dịch.

### Giai đoạn 3 — Cắt và render

- Fixed segment và smart segment.
- Điều chỉnh cue theo offset từng đoạn.
- Cắt bằng FFmpeg, ưu tiên chính xác timestamp.
- Burn-in subtitle với font tiếng Việt.
- Quản lý artifacts và cleanup.

**Điều kiện nghiệm thu:** mọi đoạn có duration đúng giới hạn, âm thanh/hình không mất đồng bộ, phụ đề không lệch offset.

### Giai đoạn 4 — Desktop UI

- Màn cấu hình lần đầu và chế độ edit.
- Dashboard, tiến độ realtime/polling.
- Transcript editor và segment editor cơ bản.
- Thao tác retry/pause/cancel/open folder.

**Điều kiện nghiệm thu:** người dùng hoàn thành toàn bộ workflow mà không dùng terminal.

### Giai đoạn 5 — Đóng gói và hardening

- PyInstaller, bundle FFmpeg/font/runtime.
- Luồng tải model lần đầu.
- Test đường dẫn Unicode, tên dài, disk full, mất mạng, API rate limit, app crash và resume.
- Tạo ZIP phát hành và checksum SHA-256.

**Điều kiện nghiệm thu:** chạy trên Windows x64 sạch không cài môi trường dev.

## 18. Chiến lược kiểm thử

- Unit test: regex video ID, source key, time conversion, chia cue, chọn điểm cắt, tạo SRT.
- Integration test: FFprobe/extract/cut/render trên fixture ngắn.
- Provider test: dùng fake transcriber/translator; không gọi API thật trong test mặc định.
- Recovery test: kill app giữa mỗi bước rồi mở lại.
- Duplicate test: rename/copy/chạm mtime và quét lại.
- Unicode test: title tiếng Việt, Nhật, emoji và đường dẫn có khoảng trắng.
- Failure test: file hỏng, thiếu audio, hết dung lượng, provider timeout/rate-limit.
- End-to-end: video Tracker tải → scanner → transcript → dịch → cắt → subtitle → output.

## 19. Tiêu chí hoàn thành MVP

MVP được coi là hoàn thành khi:

1. Nhận tự động video hoàn chỉnh từ thư mục Tracker mà không xử lý trùng.
2. Có thể cấu hình và chạy hoàn toàn bằng UI tiếng Việt.
3. Tạo transcript, bản dịch, SRT/VTT và các đoạn video.
4. Có thể xuất phụ đề rời hoặc chèn cứng.
5. Hiển thị tiến độ/lỗi và retry được theo từng công đoạn.
6. App restart vẫn tiếp tục công việc an toàn.
7. Bản Windows chạy không cần môi trường dev.
8. Không sửa hoặc xóa video nguồn và database của Tracker.

## 20. Quyết định cần hỏi người dùng ở đầu phiên triển khai

Chỉ cần xác nhận các quyết định ảnh hưởng lớn sau; các giá trị khác dùng mặc định trong tài liệu:

1. Ngôn ngữ nguồn phổ biến và ngôn ngữ đích mặc định.
2. Dịch bằng provider cloud nào, hay trước mắt dùng fake/manual translator để hoàn thiện pipeline.
3. Muốn cắt theo thời lượng cố định hay theo câu/khoảng lặng làm mặc định.
4. Phụ đề rời, chèn cứng hay cả hai.
5. Máy mục tiêu có GPU NVIDIA hay chỉ CPU, để chọn model Whisper mặc định.

## 21. Chỉ dẫn cho phiên chat triển khai mới

Đọc toàn bộ tài liệu này trước khi sửa code. Tạo project mới tại `D:\mmo\video_processor`, không tạo nó bên trong `youtube_tracker`. Thực hiện lần lượt các giai đoạn, test sau từng giai đoạn, không thay đổi code/database của Tracker nếu chưa có yêu cầu rõ ràng. Ưu tiên pipeline có thể resume, dữ liệu trung gian có cấu trúc và adapter provider thay thế được; tránh gắn chặt UI với logic FFmpeg/AI.
