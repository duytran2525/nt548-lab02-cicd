# NT548.R12 — Lab 02. CI/CD cho hạ tầng AWS và 8D Copilot

Nhóm 4 đã chạy câu 2 trên AWS cá nhân tại Sydney. [Kết quả CodePipeline](labs/02/evidence/native/) gồm ba giai đoạn, kiểm tra mạng và kiểm kê sau thu hồi. [Hướng dẫn chạy lại](docs/CodePipeline.md) trình bày cách cấp quyền và giới hạn chi phí.

[Báo cáo Word](docs/Lab02_NT548_Nhom04.docx) · [Bản PDF](docs/Lab02_NT548_Nhom04.pdf) · [Minh chứng](labs/02/evidence/) · [Danh sách job và SHA](labs/02/evidence/runs.json)

| Câu | Mã và cách chạy | Kết quả đã kiểm tra |
|---|---|---|
| 1. Terraform | [Workflow](.github/workflows/nt548-lab-terraform.yml), [mã IaC](labs/01/terraform/), [Checkov](labs/01/scripts/checkov.py) | [Lượt AWS](https://github.com/duytran2525/nt548-8d-copilot/actions/runs/49240801353) đạt 8/8 phép kiểm chính sách và 10/10 phép kiểm mạng. |
| 2. CloudFormation | [Mẫu AWS](labs/02/codepipeline/), [hướng dẫn](docs/CodePipeline.md) | [CodePipeline](labs/02/evidence/native/) đạt 3/3 giai đoạn, mạng và SSH đạt 10/10. [Lượt Academy](labs/02/evidence/pipeline.json) dùng GitHub Actions được lưu riêng. |
| 3. 8D Copilot | [Workflow kiểm thử](.github/workflows/nt548-labs.yml), [CI ứng dụng](.github/workflows/nt548-ci.yml) | [Sáu job](https://github.com/duytran2525/nt548-8d-copilot/actions/runs/46592394999) thành công, bao gồm SonarQube, build Docker và deploy K3s tạm. |

## 1. Đọc kết quả ngoại tuyến

Chạy từ thư mục gốc với Python 3.10 trở lên và Bash. Các phép thử Bash dùng công cụ GNU và mô phỏng lệnh AWS CLI, Taskcat. Có thể dùng Git Bash trên Windows. Các lệnh dưới đây không cần phiên AWS hay quyền vào mã ứng dụng.

```bash
python tests/check_evidence.py
python labs/02/tests/test_native.py -v
bash labs/02/tests/native-cleanup.sh
python labs/02/scripts/verify-pipeline.py labs/02/evidence/nt548-cfn-evidence.txt
bash labs/02/tests/pipeline-gates.sh
```

Đối với CodePipeline, bộ kiểm tra đọc [ba lượt chạy](labs/02/evidence/native/), đối chiếu sáu tệp nguồn với CodeCommit và kiểm tra thời điểm xóa stack thử trước Deploy. Hai bộ thử cục bộ có mười một ca đối chiếu và sáu ca dọn stack.

Riêng [luồng Academy](labs/02/evidence/pipeline.json) so sánh hai SHA-256 và kiểm tra bốn tình huống chặn Deploy theo sơ đồ sau.

```mermaid
flowchart LR
  Source["CodeCommit"] --> Lint["Kiểm tra 6 tệp và cfn-lint"]
  Lint --> Package["Đóng gói và tính SHA-256"]
  Package --> Test["Taskcat"]
  Test --> Clean["Xóa stack thử"]
  Clean --> Gate{"SHA-256 khớp?"}
  Gate -->|Có| Deploy["Stack đích"]
  Gate -->|Không| Stop["Dừng, dọn"]
  Deploy --> Verify["Kiểm tra mạng và dọn"]
```

## 2. Kiểm tra mã và tái lập trên AWS

Dùng Terraform 1.12.2, Python 3.12 và Docker. Chọn **Lab 02 validation**, nhánh `main`, để `include_app=false` cho riêng phần hạ tầng hoặc chạy cục bộ trong môi trường Python riêng.

```bash
python -m pip install cfn-lint==1.63.0
terraform -chdir=labs/01/terraform fmt -check -recursive
terraform -chdir=labs/01/terraform init -backend=false -lockfile=readonly
terraform -chdir=labs/01/terraform validate
terraform -chdir=labs/01/terraform test
python labs/01/scripts/checkov.py
cfn-lint -t labs/01/cloudformation/template.yml labs/01/cloudformation/modules/*.yml labs/02/codepipeline/pipeline.yml labs/02/codepipeline/personal.yml labs/02/scripts/operator.yml
```

Đọc [hướng dẫn AWS](docs/AWS.md) trước khi tạo tài nguyên. Cần ngân sách, quota, quyền tương ứng và thời gian dọn NAT. Repo mới không tự nhận runner hay thông tin đăng nhập từ đồ án. Các workflow chỉ chạy theo yêu cầu.

- **Câu 1.** Trên EC2 Linux x64 được phép, dùng runner riêng có nhãn `nt548-lab02-aws`, Python 3.12, pip, Docker, jq, curl, OpenSSH và role của lab. Sau khi xét quyền, đặt biến `ENABLE_NT548_LAB_AWS=true` trong riêng repo này. Chạy kiểm tra `preflight` trước. Chọn `academy-test` ở workflow Terraform để tạo, kiểm tra, hủy theo state riêng. Hai thao tác `apply` và `destroy` riêng lẻ dành cho máy lưu state cố định mang nhãn `nt548-lab02-state` và có `~/.local/state/nt548-labs/terraform.tfvars.json`. Không dùng hai runner của đồ án.
- **Câu 2 theo đề.** [Hướng dẫn CodePipeline](docs/CodePipeline.md) dùng [mẫu cấp role](labs/02/codepipeline/personal.yml) hoặc tài nguyên được cấp sẵn cùng [buildspec](labs/02/codepipeline/buildspec.yml). Ngày 24/12/2026, CodeBuild đã chạy cfn-lint và Taskcat, sau đó CloudFormation tạo stack đích. [Bản kiểm kê](labs/02/evidence/native/cleanup.json) ghi nhận việc thu hồi tài nguyên của cả ba lượt.
- **Câu 2 trên Academy.** Chọn `cloudformation-pipeline` sau khi đã đánh giá kết quả `preflight`. Lấy artifact `nt548-cloudformation-evidence`, dùng trình kiểm tra trên chính tệp vừa tải. Đợi xóa xong stack và đối chiếu lần kiểm kê tiếp theo trước khi tắt biến cho phép. Repo CodeCommit tạm dùng nhánh `nt548/8d-devops` riêng. Nhánh làm việc trên GitHub ở đây là `main`.

## 3. Docker, SonarQube và K3s

Thư mục `microservices` là submodule trỏ tới [mã nguồn chính xác của lượt kiểm thử](https://github.com/duytran2525/nt548-8d-copilot/tree/345d2cd8fbd83eb2c205e8ff9924413795591201). Chỉ người có quyền đọc repo ứng dụng mới tải được phần này. Các tệp hạ tầng, workflow và minh chứng nằm trực tiếp trong repo Lab 2.

```bash
git submodule update --init -- microservices
git -C microservices rev-parse HEAD
```

HEAD mong đợi là `345d2cd8fbd83eb2c205e8ff9924413795591201`. Để tái lập CI đầy đủ, cấp secret `NT548_APP_READ_TOKEN` chỉ đọc nội dung repo ứng dụng rồi chọn **Lab 02 validation** với `include_app=true` trên `main`. Các job checkout cùng SHA, tắt lưu thông tin xác thực và không dùng runner AWS. Job SonarQube phân tích `srv` và `ops/ml`. Job app dựng image, kiểm thử, quét Trivy và chuyển các image đã kiểm qua artifact. Job deploy chờ hạ tầng, ứng dụng và SonarQube hoàn tất rồi dùng k3d trên runner tạm.

Đối chiếu [quality gate](labs/02/evidence/sonar/project_status.json) với [chỉ số](labs/02/evidence/sonar/component.json). Trạng thái `OK` cùng `conditions: []` không đảm bảo mã sạch. Lượt gốc còn 13 bugs, 10 code smells và 1 vulnerability. Xem cả Argo CD, trạng thái PVC, kết quả đọc báo cáo và gợi ý của mô hình sau khi triển khai.

[Bản trích ứng dụng](labs/02/evidence/app-ci.json) đối chiếu 1.446 ca Jest đạt và 22 ca bỏ qua, cùng ID sau khi khởi động lại backend, trạng thái Argo CD và PVC. [Bộ lọc Trivy](labs/02/evidence/trivy-summary.json) chỉ xét CRITICAL có bản vá. [Mô hình được chấp nhận](labs/02/evidence/model/accepted/metrics.json) và [mô hình bị từ chối](labs/02/evidence/model/rejected/metrics.json) dùng chung ngưỡng 0,70. [Danh mục artifact](labs/02/evidence/artifacts.json) lưu mã băm các gói nguồn để người có quyền đối chiếu.

Mã hạ tầng lấy từ [bản nhóm đã tích hợp](https://github.com/duytran2525/nt548-8d-copilot/tree/13a867d628d692a778716adcf7db0bd21ace97d9/labs). Repo này tách đường dẫn checkout, quyền và nhãn runner. Các kết quả đính kèm thuộc những lần chạy gốc, chưa phải kết quả chạy lại trên repo mới.
