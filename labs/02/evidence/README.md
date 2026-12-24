# Minh chứng Lab 2

## Câu 2 trên CodePipeline

[Lượt AWS cá nhân ngày 24/12/2026](native/) có ba giai đoạn thành công trong cùng một execution, gồm một lần thử lại Deploy sau rollback. [Đối chiếu](native/verified.json) xác nhận stack thử đã xóa trước khi CloudFormation tạo stack đích. Xem riêng [10 phép kiểm mạng và SSH](native/network.json), [sự kiện các stack](native/timeline.json) và [kiểm kê sau khi dọn](native/cleanup.json). Hai lượt lỗi dừng ở BuildAndTest cũng có bản ghi riêng.

## Câu 2 trên AWS Academy

[Lượt chạy GitHub Actions](https://github.com/duytran2525/nt548-8d-copilot/actions/runs/49256605586) lấy sáu tệp từ cùng một commit CodeCommit, chạy cfn-lint và Taskcat, xóa stack thử rồi triển khai một stack độc lập bằng CloudFormation. Bước kiểm tra kết nối chạy trên stack đích. GitHub Actions thực hiện vai trò của CodeBuild và CodePipeline trong phương án thay thế này.

- [Tệp kết quả gốc](nt548-cfn-evidence.txt) được giải nén từ artifact `nt548-cloudformation-evidence`. Hai dòng `Build SHA256` và `Deploy SHA256` phải trùng nhau. Các lần đăng nhập SSH vào máy public và qua máy public vào máy private đều phải có dòng `PASS`.
- [Bản ghi có mốc thời gian](pipeline.json) lưu liên kết của job, SHA nguồn, các bước từ log và [kết quả kiểm kê sau khi dọn](https://github.com/duytran2525/nt548-8d-copilot/actions/runs/49256854488). Giờ của từng bước có độ lệch +07:00. Hai mốc tạo và cập nhật lượt chạy dùng UTC.
- [Quyền ban đầu](https://github.com/duytran2525/nt548-8d-copilot/actions/runs/49256327036) ghi nhận CodeBuild từ chối ListProjects và không tìm thấy vai trò IAM mà CodeBuild hoặc CodePipeline có thể sử dụng.

Từ thư mục gốc repo, dùng Python 3 để đối chiếu tệp kết quả. Dùng Git Bash hoặc Bash để mô phỏng lỗi Taskcat và ba trường hợp gói bị thay đổi. Hai lệnh chạy ngoại tuyến.

```bash
python labs/02/scripts/verify-pipeline.py labs/02/evidence/nt548-cfn-evidence.txt
bash labs/02/tests/pipeline-gates.sh
```

Bộ kiểm tra đọc nội dung và thứ tự các dòng. Để đối chiếu với bản GitHub cung cấp, tải lại artifact của đúng lượt chạy bằng GitHub CLI có quyền đọc repo private rồi so sánh hai tệp.

```bash
gh run download 49256605586 -R duytran2525/nt548-8d-copilot -n nt548-cloudformation-evidence -D nt548-check
git diff --no-index --ignore-cr-at-eol labs/02/evidence/nt548-cfn-evidence.txt nt548-check/nt548-cfn-evidence.txt
```

## Các lượt kiểm tra liên quan

- [Terraform và Checkov](terraform.json) dành cho Lab 1 và câu 1 Lab 2.
- [CloudFormation với Taskcat](cloudformation.json) là lần kiểm thử trực tiếp mạng thử ở Lab 1.
- [Kiểm kê ban đầu sau Lab 1](preflight.json) đi cùng hai kết quả trên.
- [Docker, SonarQube và K3s](https://github.com/duytran2525/nt548-8d-copilot/actions/runs/46592394999) dành cho câu 3.
