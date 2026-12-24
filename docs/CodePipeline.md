# Lab 2, câu 2. Chạy CodePipeline trên tài khoản AWS cá nhân

**Trạng thái hiện tại.** [Lượt trên Academy](../labs/02/evidence/pipeline.json) dùng GitHub Actions. Cấu hình dưới đây đã qua kiểm tra cục bộ. Nhóm còn cần kết quả chạy trên CodePipeline và CodeBuild.

Dùng PowerShell 7.4+, AWS CLI v2 và Python 3.10+ tại thư mục gốc của repo Lab 2. Không cần submodule ứng dụng, runner của đồ án hay quyền AWS của thành viên khác. Không chạy các lệnh tạo tài nguyên trước khi chủ tài khoản kiểm tra và chấp thuận chi phí.

## 1. Kiểm tra trước khi chạy

- Tại **Billing**, xem loại gói, credit còn dùng được, hạn sử dụng và ngân sách. Nếu cần bảo đảm không trả tiền và chưa xác nhận được gói phù hợp, dừng ở bước này. [AWS Free Tier](https://aws.amazon.com/vi/free/) có điều kiện. [NAT Gateway và IPv4 công khai](https://aws.amazon.com/vpc/pricing/) có thể phát sinh phí, kể cả khi chỉ chạy thử. Còn có EC2, EBS, S3, log, build và pipeline.
- Dùng phiên tạm của chủ tài khoản, tránh dùng root. Kiểm tra đúng Region, đủ quota cho một build Linux Small, hai `t3.micro` (4 vCPU), VPC, NAT Gateway và một EIP. Kiểm tra CodeCommit, CodeBuild, CodePipeline, CloudFormation, Lambda, SSM, S3, CloudWatch Logs, IAM và `iam:PassRole`. Các lệnh liệt kê chỉ kiểm tra quyền đọc.
- Đọc [personal.yml](../labs/02/codepipeline/personal.yml) trước khi dùng. Mẫu tạo các role cho EC2, Lambda, CloudFormation, CodeBuild và CodePipeline, cùng instance profile, log group, repo CodeCommit và bucket S3 riêng. Một số quyền thay đổi mạng áp dụng trong cả Region. Chỉ dùng mẫu trong tài khoản thử nghiệm tách biệt, giới hạn người ghi vào repo nguồn và người sửa pipeline. Với tài khoản đang có dịch vụ quan trọng, nhờ chủ tài khoản cấp role phù hợp theo mục cuối.
- Thay profile, Region và đường dẫn khóa public bên dưới. Dùng khóa riêng cho bài lab, giữ private key ngoài repo. Lấy IPv4 công khai của máy thử từ mạng đang dùng. Tránh ghi phiên terminal, địa chỉ IP, ARN hoặc khóa vào Git.

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$env:AWS_PROFILE = Read-Host 'AWS profile for this lab'
$region = Read-Host 'AWS Region'
if (!$env:AWS_PROFILE -or !$region) { throw 'Choose a profile and a Region' }
if ($env:AWS_ACCESS_KEY_ID -or $env:AWS_SECRET_ACCESS_KEY -or $env:AWS_SESSION_TOKEN) {
    throw 'Open a clean shell using the selected AWS profile'
}
$env:AWS_REGION = $env:AWS_DEFAULT_REGION = $region
$env:AWS_PAGER = ''
$owner = aws sts get-caller-identity --output json | ConvertFrom-Json
if (!$owner.Account -or $owner.Arn -match ':root$') { throw 'Use a non-root lab identity' }
aws codecommit list-repositories --max-items 1 --output json | Out-Null
aws codebuild list-projects --max-items 1 --output json | Out-Null
aws codepipeline list-pipelines --max-items 1 --output json | Out-Null
$keyPath = Read-Host 'Absolute path to SSH public key (.pub)'
if ($keyPath -notmatch '\.pub$') { throw 'Expected a public key file' }
$publicKey = ((Get-Content -LiteralPath $keyPath -Raw).Trim() -split '\s+')[0..1] -join ' '
if ($publicKey -notmatch '^ssh-(ed25519|rsa) [A-Za-z0-9+/]+=*$') { throw 'Invalid SSH public key' }
$cidr = (Read-Host 'Current public IPv4 without prefix').Trim() + '/32'
python -c "import ipaddress,sys; ip=ipaddress.ip_interface(sys.argv[1]); sys.exit(0 if ip.version==4 and ip.ip.is_global and ip.network.prefixlen==32 else 1)" $cidr
$dir = 'labs/02/codepipeline'
$base = 'nt548-g4-' + [guid]::NewGuid().ToString('N').Substring(0,8)
$pipeStack = "$base-pipe"
$testStack = "$pipeStack-test"
$target = "$base-app"
```

Đối chiếu riêng `$owner.Account` với tài khoản trên Console. Giữ lại tên `$base` và Region ở máy để tìm đúng tài nguyên nếu phiên bị ngắt. Mỗi lần chạy dùng một tên mới. Nếu lệnh lỗi, xem sự kiện của đúng stack trước khi tiếp tục.

## 2. Tạo môi trường riêng và ghi nguồn

Chỉ chạy sau khi được chủ tài khoản đồng ý. Mẫu đặt tên tài nguyên theo `$base`, không dùng `LabRole` hoặc `LabInstanceProfile` của Academy.

```powershell
$baseId = aws cloudformation create-stack --stack-name $base --template-body "file://$dir/personal.yml" `
  --capabilities CAPABILITY_IAM --tags Key=Project,Value=nt548-labs --query StackId --output text
aws cloudformation wait stack-create-complete --stack-name $baseId
$outputs = aws cloudformation describe-stacks --stack-name $baseId --query 'Stacks[0].Outputs' --output json | ConvertFrom-Json
$values = @{}
foreach ($entry in $outputs) { $values[$entry.OutputKey] = $entry.OutputValue }
if ($values.TargetStackName -ne $target -or $values.RepositoryName -ne "$base-source") { throw 'Wrong stack' }
$revision = python "$dir/publish-source.py" --repo $values.RepositoryName --branch 'nt548/8d-devops' --region $region
if ($revision -notmatch '^[a-f0-9]{40}$') { throw 'Expected a new CodeCommit revision' }
```

[publish-source.py](../labs/02/codepipeline/publish-source.py) đưa bốn template, [buildspec](../labs/02/codepipeline/buildspec.yml) và [script tham số](../labs/02/codepipeline/taskcat-config.py) lên nhánh `nt548/8d-devops` của **CodeCommit**. Nhánh này độc lập với GitHub.

## 3. Khởi tạo pipeline và kiểm tra kết quả

Tạo [pipeline.yml](../labs/02/codepipeline/pipeline.yml) **có thể khởi chạy ngay**. Chỉ chạy một lần. Không đẩy thêm commit khi đang kiểm tra. Dừng nếu chưa đủ thời gian theo dõi và thu hồi.

```powershell
$params = @($outputs | ForEach-Object { @{ParameterKey=$_.OutputKey; ParameterValue=$_.OutputValue} })
$params += @{ParameterKey='OperatorPublicKey'; ParameterValue=$publicKey}
$params += @{ParameterKey='OperatorCidr'; ParameterValue=$cidr}
$file = New-TemporaryFile
try {
    ConvertTo-Json -InputObject $params -Depth 4 | Set-Content -LiteralPath $file.FullName -Encoding utf8NoBOM
    $pipeId = aws cloudformation create-stack --stack-name $pipeStack --template-body "file://$dir/pipeline.yml" `
      --parameters "file://$($file.FullName)" --tags Key=Project,Value=nt548-labs --query StackId --output text
} finally {
    Remove-Item -LiteralPath $file.FullName
}
aws cloudformation wait stack-create-complete --stack-name $pipeId
$pipeline = aws cloudformation describe-stacks --stack-name $pipeId --output json `
  --query 'Stacks[0].Outputs' | ConvertFrom-Json | Where-Object OutputKey -eq PipelineName | Select-Object -ExpandProperty OutputValue
aws codepipeline list-pipeline-executions --pipeline-name $pipeline --max-items 1 --query 'pipelineExecutionSummaries[0].status' --output text
```

Trong CodePipeline, mở lần chạy có commit trùng `$revision`. Cần trạng thái **Succeeded** ở cả Source, BuildAndTest và Deploy của cùng một execution. Đối chiếu log CodeBuild có cfn-lint và Taskcat, stack thử `$testStack` đã xóa, stack đích `$target` và ba stack con đã tạo xong. Lưu ảnh trước khi dọn.

Đợi cả hai EC2 vượt health checks và chuyển sang Online trong Systems Manager. [verify.py](../labs/01/scripts/verify.py) gửi lệnh kiểm tra qua SSM đến hai máy của stack đích. Ở chế độ này có tám dòng PASS, gồm đường SSH đến cổng 22 và địa chỉ IP ra Internet qua NAT. Hai lần đăng nhập SSH thật là phép thử riêng trong [AWS.md](AWS.md).

```powershell
if ($env:LAB_OPERATOR_INSTANCE -or $env:LAB_OPERATOR_GROUP) { throw 'Use a clean shell without the Academy client' }
python labs/01/scripts/verify.py --stack $target --operator-cidr $cidr --region $region
```

### Đối chiếu một lượt chạy trước khi thu hồi

Chọn Execution ID của lượt có đúng SHA trên CodePipeline. Chạy khi stack đích còn tồn tại. [verify-native.py](../labs/02/codepipeline/verify-native.py) chỉ đọc dữ liệu AWS. Cần quyền đọc execution, action, build, log stream và stack. Script dành cho lần tạo mới, từ chối dữ liệu có nhiều lần thử lại trong cùng một execution.

```powershell
$execution = Read-Host 'CodePipeline execution ID'
$result = python "$dir/verify-native.py" --base $base --region $region --pipeline $pipeline --execution $execution --revision $revision
if ($LASTEXITCODE -ne 0) { throw 'Evidence check failed' }
$result | ConvertFrom-Json | Out-Null
New-Item -ItemType Directory -Force labs/02/evidence/native | Out-Null
$result | Set-Content "labs/02/evidence/native/$revision.json" -Encoding utf8NoBOM
```

Kết quả gồm SHA, thời điểm, ba trạng thái, hai dòng xác nhận từ CodeBuild, stack thử đã xóa và ba stack con ở đích. Chỉ hai tệp `packaged.yml` và `parameters.json` đi tiếp sang Deploy. Chạy `python labs/02/tests/test_native.py -v` để kiểm tra bộ đối chiếu bằng dữ liệu mô phỏng.

Lưu riêng kết quả mạng và thu hồi. Chỉ đưa dữ liệu đã che thông tin nhạy cảm vào `labs/02/evidence/native/`. Không đưa artifact thô, tham số, ID tài khoản, IP hay khóa vào Git. Giữ nguyên kết quả Academy cũ. Nếu thất bại, ghi đúng stage, thao tác và mã lỗi, rồi dọn phần đã tạo.

## 4. Thu hồi sau mỗi lần thử, kể cả khi lỗi

1. Kiểm tra lại tài khoản và Region. Ngừng ghi nguồn, đợi pipeline và CodeBuild ngừng thực thi. Xác nhận từng tài nguyên qua Events, Tags và Resources của chính stack vừa tạo.
2. Trong CloudFormation, xóa stack pipeline `$pipeStack` trước để ngăn chạy lại. Xóa stack đích `$target` và stack thử `$testStack` nếu còn. Đợi các stack và stack con về DELETE_COMPLETE. Giữ stack nền và các role trong lúc dọn.
3. Kiểm tra EC2, volume, VPC, NAT Gateway và EIP của lần chạy. Nếu có DELETE_FAILED, xem Events và xử lý đúng tài nguyên đang vướng. Tránh xóa theo tên gần giống.
4. Sau khi lưu minh chứng, mở đúng bucket từ `$values.ArtifactBucket` ở stack nền và dọn đối tượng của bài. Xóa stack `$base` để dọn bucket, repo CodeCommit tạm, log group, profile và role do mẫu tạo. Kiểm kê lại trên Console và theo dõi Billing vì chi phí có thể cập nhật trễ.

## Nếu đã có role và bucket phù hợp

Có thể bỏ qua mẫu personal.yml khi chủ tài khoản cấp sẵn tài nguyên tương đương. [pipeline.yml](../labs/02/codepipeline/pipeline.yml) nhận `RepositoryName`, `ArtifactBucket`, `PipelineRoleArn`, `BuildRoleArn`, `DeployRoleArn`, `InstanceProfile`, `LambdaRoleName`, `TargetStackName`, `OperatorCidr` và `OperatorPublicKey`. Dùng tên role Lambda ở đường dẫn gốc, tên instance profile và ba ARN đúng loại dịch vụ. Giới hạn `iam:PassRole` theo role đích và dịch vụ. Với phương án này phải tự cấp đầu vào thay cho `$outputs` và chỉ dọn tài nguyên mới do bài tạo.

Tài liệu AWS về [quyền CodePipeline](https://docs.aws.amazon.com/codepipeline/latest/userguide/how-to-custom-role.html), [role CodeBuild](https://docs.aws.amazon.com/codebuild/latest/userguide/setting-up-service-role.html), [ủy quyền cho dịch vụ](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_use_passrole.html) và [role CloudFormation](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-iam-servicerole.html).

