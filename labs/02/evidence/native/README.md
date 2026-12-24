# Câu 2 · CodePipeline tại Sydney

Ngày 24/12/2026, nhóm chạy CodePipeline V1 ở `ap-southeast-2`. Giờ trong bảng là giờ Việt Nam (UTC+7). Các tệp JSON giữ múi giờ của từng nguồn.

## Lượt thứ ba và lần thử lại Deploy

CodeCommit, nhánh `nt548/8d-devops`, commit `4fc8130ba1af81a86eb5cfa7fb094362e431c18a`. Đây là SHA của repo nguồn tạm trên AWS. Sáu tệp đầu vào khớp từng byte với bản trong repo Lab 2 tại thời điểm chạy.

| Giai đoạn | Dịch vụ | Bắt đầu | Kết thúc | Trạng thái |
|---|---|---|---|---|
| Source | CodeCommit | 19:36:23 | 19:36:26 | Succeeded |
| BuildAndTest | CodeBuild | 19:36:26 | 19:44:05 | Succeeded |
| Deploy | CloudFormation | 19:44:06 | 19:44:39 | Failed |
| Deploy | CloudFormation | 19:46:30 | 19:50:40 | Succeeded |

- [Lần Deploy đầu tiên](before-retry.json) bị rollback. [Sự kiện Network](role-failure.json) cho thấy CloudFormation thiếu quyền chuyển DeployRole cho stack con. Nhóm xóa stack đã rollback, chỉ cấp `iam:PassRole` trên chính DeployRole cho dịch vụ CloudFormation và thử lại Deploy. Hai lần dùng cùng cấu hình, cùng vị trí BuildOutput trên S3 và cùng SHA-256 của ZIP. Source và BuildAndTest không chạy lại.
- [Chi tiết lượt 3](attempt-3.json) gồm các action, phiên bản Taskcat, log chọn lọc, pha CodeBuild, SHA-256 của sáu tệp nguồn và của ZIP BuildOutput đã tải từ S3. ZIP chỉ chứa `packaged.yml` và `parameters.json`.
- [Kết quả đối chiếu](verified.json) do [verify-native.py](../../codepipeline/verify-native.py) đọc từ AWS. Sự kiện gốc `DELETE_COMPLETE` của stack thử lúc **19:43:38** xảy ra trước Deploy. Stack đích cùng Network, Security và Compute đều đạt `CREATE_COMPLETE`.
- [Mạng và SSH](network.json) kiểm tra lúc **19:54:30**. Hai EC2 qua kiểm tra trạng thái và kết nối SSM. Tám phép kiểm của [verify.py](../../../01/scripts/verify.py) gồm cấu trúc mạng, chính sách SSH, IMDSv2 và đường ra HTTPS. Hai lần đăng nhập thật chạy `id -un` bằng OpenSSH, đối chiếu khóa máy chủ qua SSM, vào máy private bằng ProxyJump qua máy public.
- [Vòng đời stack](timeline.json) trích từ sự kiện CloudFormation của các stack gốc, kết hợp trạng thái cuối của từng stack con. [Kiểm kê](cleanup.json) lúc **20:01:18** xác nhận xóa 19 stack (7 gốc và 12 con). Các số đếm chỉ xét tài nguyên lab, riêng `volumesInRegion` đếm toàn bộ EBS trong Region. EC2 đã terminated và NAT đã deleted không tính là còn hoạt động.

## Hai lần dừng trước Deploy

1. [Lượt 1](attempt-1.json) tạo được stack thử. CloudFormation gặp lỗi khi xóa cặp khóa và Taskcat bị từ chối đọc danh sách stack. Nhóm dọn lại stack bằng phiên chủ tài khoản, bổ sung `ssm:DeleteParameter` cho đường dẫn cặp khóa EC2 và chờ xóa theo đúng ID trong buildspec.
2. [Lượt 2](attempt-2.json) tự xóa xong stack thử. Taskcat 0.9.58 vẫn gọi `DescribeStacks` không kèm tên để tìm stack con khi lập báo cáo. Nhóm cấp quyền đọc cho BuildRole trong Region và chạy lượt 3 với cùng commit. [Các sự kiện CloudTrail](errors.json) chỉ giữ thời điểm, thao tác, loại lỗi và vai trò. `ParameterNotFound` sau khi cấp quyền khác với `AccessDenied` ở lượt đầu.

## Cách đối chiếu

Chạy `python tests/check_evidence.py` từ gốc repo ở bản nộp. Lệnh đọc tệp cục bộ, kiểm tra nguồn, thứ tự thời gian, trạng thái, mười phép kiểm và kết quả thu hồi. Các bản trích dùng trường chọn lọc từ CodePipeline, CodeBuild, CloudWatch Logs, CloudTrail và CloudFormation. Mã execution được băm để phân biệt các lượt. Nhóm không lưu khóa, địa chỉ, ARN, ID tài khoản, tham số hay ZIP gốc trong Git. Tài nguyên lab đã thu hồi nên các bản trích chỉ phục vụ đối chiếu ngoại tuyến.
