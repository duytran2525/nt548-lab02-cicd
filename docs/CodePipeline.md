# Chạy trên tài khoản hỗ trợ CodeBuild và CodePipeline

Chuẩn bị `$cidr` và `$publicKey` theo [hướng dẫn AWS](AWS.md). Gán tên bucket cho `$bucket` và ba ARN đã được cấp cho `$pipelineRole`, `$buildRole`, `$deployRole`. Kiểm tra quota, quyền của role Lambda và instance profile. Đối chiếu chi phí và dọn tài nguyên của lần chạy trước khi bắt đầu.

Mẫu này vẫn được giữ để chạy khi có môi trường cấp đủ quyền. Nó chưa được chạy trọn quy trình trên tài khoản Academy hiện tại.

CodeBuild chạy `cfn-lint`, đóng gói nested templates và chạy Taskcat với một stack tạm theo một region. Sau khi stack kiểm thử được dọn, CodePipeline dùng artifact đã kiểm để triển khai stack `nt548-lab-cfn-pipeline`.

Chạy từ thư mục gốc repo và dùng nhánh `nt548/8d-devops` trong CodeCommit (repo GitHub của lab dùng `main`). Cần repo CodeCommit cho riêng lab, một S3 bucket artifact private và ba role có trust tương ứng với CodePipeline, CodeBuild và CloudFormation. Role pipeline cần đọc CodeCommit và S3, chạy CodeBuild, gọi CloudFormation và pass role deploy. Role build cần ghi log/S3, tạo và dọn stack Taskcat, cung cấp các quyền tài nguyên của stack. Role deploy cần quyền cho mọi thành phần của stack và pass role Lambda, EC2 theo cấu hình. Dùng role có sẵn và báo lại quyền bị từ chối trước khi triển khai. Tạo repo nguồn nếu cần, rồi chạy:

```powershell
aws codecommit create-repository --repository-name nt548-lab-cloudformation
python labs/02/codepipeline/publish-source.py --repo nt548-lab-cloudformation
aws cloudformation deploy --stack-name nt548-lab-pipeline --template-file labs/02/codepipeline/pipeline.yml `
  --parameter-overrides "ArtifactBucket=$bucket" "OperatorCidr=$cidr" "OperatorPublicKey=$publicKey" `
  "PipelineRoleArn=$pipelineRole" "BuildRoleArn=$buildRole" "DeployRoleArn=$deployRole"
python labs/01/scripts/verify.py --stack nt548-lab-cfn-pipeline --operator-cidr "$cidr"
```

Vào CodePipeline để đối chiếu revision CodeCommit và trạng thái cả ba stage. Lấy báo cáo từ `taskcat_outputs` trong artifact build. Khi đã nghiệm thu, dừng cập nhật nguồn của pipeline và dọn stack triển khai, stack pipeline và artifact dùng riêng theo phạm vi cho phép.

