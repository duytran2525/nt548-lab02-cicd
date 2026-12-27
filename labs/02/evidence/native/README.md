# Câu 2 · CodePipeline tại Sydney

Ngày 24/12/2026, nhóm chạy CodePipeline V1 ở `ap-southeast-2`. Giờ trong bảng là giờ Việt Nam (UTC+7). Các tệp JSON giữ múi giờ của từng nguồn.

## Lượt thứ ba và lần thử lại Deploy

CodeCommit, nhánh `nt548/8d-devops`, commit `4fc8130ba1af81a86eb5cfa7fb094362e431c18a`. Đây là SHA của repo nguồn tạm trên AWS. Sáu tệp đầu vào khớp từng byte với bản trong repo Lab 2 tại thời điểm chạy.

### Đối chiếu nguồn của cả ba lượt

| Lượt | Mã CodeCommit | Bản GitHub có cùng sáu tệp | Bước dừng hoặc hoàn tất |
|---|---|---|---|
| [1](attempt-1.json) | `d61a6fe6cef3` | [c439750](https://github.com/duytran2525/nt548-lab02-cicd/tree/c439750768875cc8ab4f57b5bc50e77dcc46b602) | BuildAndTest thất bại, có lỗi khi dọn stack thử. |
| [2](attempt-2.json) | `4fc8130ba1af` | [b5c062e](https://github.com/duytran2525/nt548-lab02-cicd/tree/b5c062efec78861418fb27d76241f7df98bf7af6) | Đã dọn được stack thử, BuildAndTest vẫn thất bại. |
| [3](attempt-3.json) | `4fc8130ba1af` | [9b2c1da](https://github.com/duytran2525/nt548-lab02-cicd/tree/9b2c1dab9e3c5fa541f78eff43478d6771345360) | Thử lại riêng Deploy và hoàn tất cả ba giai đoạn. |

Đối chiếu SHA-256 của từng tệp trong `codeCommitFiles` cho thấy chỉ `buildspec.yml` đổi sau lượt 1. Phiên bản GitHub trong bảng dùng để tra cứu nội dung, có thể được commit sau lúc chạy AWS. Hai mẫu cấp quyền và tạo pipeline nằm ngoài sáu tệp. Nhóm có thể sửa IAM trong stack nền mà vẫn giữ revision nguồn. Để kiểm tra cả ba phiên bản, dùng bản clone có đủ lịch sử Git và chạy `python labs/02/scripts/verify_native_evidence.py --git-history`.

### Trình tự lượt 3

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
2. [Lượt 2](attempt-2.json) tự xóa xong stack thử. Taskcat 0.9.58 vẫn gọi `DescribeStacks` không kèm tên để tìm stack con khi lập báo cáo. Nhóm cấp quyền đọc cho BuildRole trong Region và chạy lượt 3 với cùng commit. Vì commit không đổi, nhóm khởi chạy lượt này bằng lệnh `StartPipelineExecution`. Tên pipeline là output `PipelineName` của stack pipeline, lấy như trong [hướng dẫn CodePipeline](../../../../docs/CodePipeline.md), rồi chạy lại cùng commit bằng `aws codepipeline start-pipeline-execution --pipeline-name <PipelineName> --region ap-southeast-2`. [Các sự kiện CloudTrail](errors.json) chỉ giữ thời điểm, thao tác, loại lỗi và vai trò. `ParameterNotFound` sau khi cấp quyền khác với `AccessDenied` ở lượt đầu.

## Kiểm tra mạng và thu hồi

Tám dòng đầu của [network.json](network.json) lần lượt kiểm tra VPC và subnet, IGW và NAT, hai tuyến mặc định, luật SSH và nhóm mặc định, vị trí EC2 và IMDSv2, dịch vụ SSH trên private, IP nguồn HTTPS của public và IP nguồn HTTPS của private. Hai dòng cuối ghi nhận đăng nhập SSH từ máy kiểm thử đến public và qua public đến private. Bản trích chỉ có thời điểm kiểm tra chung, không có bản ghi riêng của từng phiên.

Từ [timeline.json](timeline.json), đếm theo từng vòng đời tạo và xóa. Các stack tái sử dụng tên qua nhiều lượt vẫn có vòng đời riêng.

| Thành phần | Gốc | Con | Trạng thái cuối |
|---|---:|---:|---|
| Nền và pipeline | 2 | 0 | DELETE_COMPLETE |
| Ba lần thử Taskcat | 3 | 9 | DELETE_COMPLETE |
| Đích bị rollback khi tạo Network | 1 | 0 | DELETE_COMPLETE |
| Đích thành công sau retry | 1 | 3 | DELETE_COMPLETE |
| Tổng | 7 | 12 | 19 stack đã xóa |

Sau phép kiểm lúc 19:54:30, nhóm xóa xong pipeline lúc 19:54:53, stack đích lúc 20:00:22 và stack nền lúc 20:01:02. Đến 20:01:18, cả 20 trường trong `remaining` đều bằng 0. Số liệu `resourcesDeleted = 119` là tổng hợp trong [cleanup.json](cleanup.json). Số này phù hợp với cấu trúc mẫu (12 mục nền, 2 mục pipeline, 4 cây đủ 26 mục và 1 lần tạo Network bị lỗi). Danh sách ID đã được lược bỏ nên không thể xác nhận từng tài nguyên riêng lẻ từ bản trích. Kết quả kiểm kê chỉ phản ánh thời điểm và phạm vi đã ghi.

## Cách đối chiếu

Chạy `python tests/check_evidence.py` từ gốc repo ở bản nộp. Lệnh đọc tệp cục bộ, kiểm tra nguồn, thứ tự thời gian, trạng thái, mười phép kiểm và kết quả thu hồi. Các bản trích dùng trường chọn lọc từ CodePipeline, CodeBuild, CloudWatch Logs, CloudTrail và CloudFormation. Mã execution được băm để phân biệt các lượt. Nhóm không lưu khóa, địa chỉ, ARN, ID tài khoản, tham số hay ZIP gốc trong Git. Tài nguyên lab đã thu hồi nên các bản trích chỉ phục vụ đối chiếu ngoại tuyến.

Trong [before-retry.json](before-retry.json) và [attempt-3.json](attempt-3.json), `buildArtifact.sha256` cùng bằng `5dddda62f0d6c8472e3a61dc41e51459838e6776ce8943c74d5f1f70504e2716`. Chỉ mã băm được lưu. Trình kiểm tra ngoại tuyến đối chiếu hai bản ghi, không tải ZIP từ S3. Mã băm gói của [lượt Academy](../pipeline.json) được tính theo cách khác.
