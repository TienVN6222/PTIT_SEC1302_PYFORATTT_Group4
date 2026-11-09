\# Nhật ký AI — Đức Trí — C3



\## Mốc 1: xử lý nhãn và kiểm tra offline



\- AI sử dụng: ChatGPT (OpenAI).

\- AI hỗ trợ: soạn hàm quarantine\_labels, đoạn chạy thử và các assert;

&#x20; giải thích dictionary, copy, return và điều kiện \_\_main\_\_.

\- Tôi thực hiện: tạo file responder/quarantine.py và chạy bằng

&#x20; Python 3.13.17 trên Windows.

\- Kết quả: Before giữ nguyên; After giữ app, đổi serving thành "false",

&#x20; thêm quarantine thành "true"; Offline checks: PASS.

\- Phạm vi: kiểm tra logic bằng dictionary mẫu, chưa thay đổi Pod thật

&#x20; hoặc kiểm tra EndpointSlice trên Kubernetes.

## Mốc 2: tạo kế hoạch cách ly từ dữ liệu Pod



\- AI sử dụng: ChatGPT (OpenAI).

\- AI hỗ trợ: soạn hàm build\_plan, dữ liệu Pod mẫu và các assert;

&#x20; giải thích metadata, UID, resourceVersion, JSON và cơ chế import.

\- Tôi thực hiện: thêm code, chạy kiểm tra bằng Python 3.13.17

&#x20; trên Windows và kiểm tra import hai hàm.

\- Kết quả: Pod plan checks: PASS; lệnh import chỉ hiện Import OK.

\- Kế hoạch giữ thông tin nhận diện Pod, nhãn trước/sau và changed;

&#x20; dữ liệu đầu vào không bị thay đổi.

\- Phạm vi: kiểm tra offline, chưa gửi yêu cầu cập nhật tới Kubernetes.

## Mốc 3: tạo JSON Patch có điều kiện kiểm tra



\- AI sử dụng: ChatGPT (OpenAI).

\- AI hỗ trợ: soạn hàm build\_patch, các assert và giải thích

&#x20; JSON Patch, op/path/value, kiểm tra UID và resourceVersion.

\- Tôi thực hiện: thêm code và chạy bằng Python 3.13.17 trên Windows.

\- Kết quả: JSON Patch checks: PASS; import ba hàm chỉ hiện Import OK.

\- Đã kiểm tra payload có đúng các thao tác, giữ nhãn app,

&#x20; và trả danh sách rỗng khi không cần thay đổi nhãn.

\- Phạm vi: kiểm tra offline; chưa gửi patch tới Kubernetes

&#x20; hoặc xác nhận cách ly Pod thật.

## Mốc 4: đọc Pod và xem trước bằng mock



\- AI: ChatGPT (OpenAI), soạn run\_kubectl, preview\_quarantine

&#x20; và phần thử nghiệm; giải thích subprocess và tham số runner.

\- Tôi chạy trên Windows bằng Python 3.13.17.

\- Kết quả: Dry-run checks: PASS; import chỉ hiện Import OK.

\- Mock xác nhận yêu cầu đọc đúng Pod và không yêu cầu cập nhật.

\- Chưa gọi kubectl thật hoặc kiểm thử cluster.

## Mốc 5: thực thi cách ly nhãn, snapshot và lịch sử



\- AI sử dụng: ChatGPT (OpenAI).

\- AI hỗ trợ: soạn responder/quarantine\_action.py và

&#x20; tests/test\_c3\_action.py; hướng dẫn luồng xử lý và kiểm thử.

\- Tôi thực hiện: thêm hai file vào repo, chạy kiểm thử bằng

&#x20; Python 3.13.17 trên Windows và kiểm tra import.

\- Kết quả: 9/9 tests đạt; import chỉ hiện Import OK.

\- Đã kiểm tra bằng API giả: dry-run, áp dụng patch, snapshot,

&#x20; gọi lặp, lỗi, timeout và điều kiện UID/phiên bản.

\- Các thử nghiệm dùng thư mục tạm; chưa cập nhật Pod thật

&#x20; hoặc xác nhận EndpointSlice trên cluster.

