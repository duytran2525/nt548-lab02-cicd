# Lab 2, câu 2. Chạy CodePipeline trên tài khoản AWS cá nhân

Ngày 24/12/2026, [lượt thứ ba tại Sydney](../labs/02/evidence/native/) hoàn tất Source → BuildAndTest → Deploy sau một lần thử lại riêng Deploy với cùng gói. Mạng và SSH đạt 10/10. Nhóm đã thu hồi các tài nguyên tạm. [Lượt Academy](../labs/02/evidence/pipeline.json) trước đó dùng GitHub Actions.

Dùng PowerShell 7.4+, AWS CLI v2 và Python 3.10+ tại thư mục gốc của repo Lab 2. Không cần submodule ứng dụng, runner của đồ án hay quyền AWS của thành viên khác. Không chạy các lệnh tạo tài nguyên trước khi chủ tài khoản kiểm tra và chấp thuận chi phí.

## Đối chiếu kết quả đã nộp mà không mở AWS

Chạy `python tests/check_evidence.py` từ gốc repo. Xem thêm [các lệnh thử lỗi](../README.md#1-đọc-kết-quả-ngoại-tuyến) và [bảng mốc thời gian](../labs/02/evidence/native/README.md). Lượt Academy ngày 14/12 ở `us-east-1` kiểm tra gói bằng GitHub Actions. Lượt Sydney ngày 24/12 ở `ap-southeast-2` mới là lượt chấm quy trình CodePipeline.

| Yêu cầu câu 2 (trang 2 của đề) | Cấu hình của nhóm | Dữ liệu để kiểm tra |
|---|---|---|
| CloudFormation tạo lại hạ tầng Lab 1 | [Mẫu cha](../labs/01/cloudformation/template.yml), [mạng](../labs/01/cloudformation/modules/network.yml), [security group](../labs/01/cloudformation/modules/security.yml) và [EC2](../labs/01/cloudformation/modules/compute.yml) | [Ba stack con](../labs/02/evidence/native/verified.json) và [10 phép kiểm](../labs/02/evidence/native/network.json) |
| CodeBuild chạy cfn-lint và Taskcat | [buildspec.yml](../labs/02/codepipeline/buildspec.yml), [tham số dùng chung](../labs/02/codepipeline/taskcat-config.py) | [Các pha build và log chọn lọc](../labs/02/evidence/native/attempt-3.json), [thời điểm xóa stack thử](../labs/02/evidence/native/timeline.json) |
| CodePipeline lấy nguồn từ CodeCommit và tự động triển khai | [Sáu tệp đầu vào](../labs/02/codepipeline/publish-source.py) và [ba giai đoạn](../labs/02/codepipeline/pipeline.yml) | [Trước khi thử lại](../labs/02/evidence/native/before-retry.json) và [kết quả cuối](../labs/02/evidence/native/attempt-3.json) có cùng dấu vết execution và BuildOutput |

Đây là dữ liệu đã lọc. Có thể tính lại SHA-256 của sáu tệp tại máy. Với ZIP BuildOutput, chỉ so sánh được mã băm và danh sách tệp trong hai bản ghi. Hai tệp bên trong là `packaged.yml` và `parameters.json`. Các mẫu con được tham chiếu qua S3. Lượt Academy tính mã băm theo cách khác, gồm cả ba mẫu con.

## 1. Kiểm tra trước khi chạy

- Tại **Billing**, xem loại gói, credit còn dùng được, hạn sử dụng và ngân sách. Nếu cần bảo đảm không trả tiền và chưa xác nhận được gói phù hợp, dừng ở bước này. [AWS Free Tier](https://aws.amazon.com/vi/free/) có điều kiện. [NAT Gateway và IPv4 công khai](https://aws.amazon.com/vpc/pricing/) có thể phát sinh phí, kể cả khi chỉ chạy thử. Còn có EC2, EBS, S3, log, build và pipeline.
- Dùng phiên tạm của chủ tài khoản, tránh dùng root. Kiểm tra đúng Region, đủ quota cho một build Linux Small, hai `t3.micro` (4 vCPU), VPC, NAT Gateway và một EIP. Kiểm tra CodeCommit, CodeBuild, CodePipeline, CloudFormation, Lambda, SSM, S3, CloudWatch Logs, IAM và `iam:PassRole`. Các lệnh liệt kê chỉ kiểm tra quyền đọc.
- Đọc [personal.yml](../labs/02/codepipeline/personal.yml) trước khi dùng. Mẫu tạo các role cho EC2, Lambda, CloudFormation, CodeBuild và CodePipeline, cùng instance profile, log group, repo CodeCommit và bucket S3 riêng. Một số quyền thay đổi mạng áp dụng trong cả Region. Chỉ dùng mẫu trong tài khoản thử nghiệm tách biệt, giới hạn người ghi vào repo nguồn và người sửa pipeline. Với tài khoản đang có dịch vụ quan trọng, nhờ chủ tài khoản cấp role phù hợp theo mục cuối.
- Taskcat 0.9.58 gọi `DescribeStacks` không kèm tên để tìm stack con khi lập báo cáo. BuildRole được đọc các stack trong Region. Khi xóa cặp khóa EC2, CloudFormation cần `ssm:DeleteParameter` trên đường dẫn `/ec2/keypair/key-*`, kể cả khi nhập khóa public. Quyền này cũng có thể ảnh hưởng tham số cặp khóa khác. Khi tạo stack con, DeployRole chỉ được chuyển chính nó cho CloudFormation qua `iam:PassRole`. Kiểm tra trước khi cấp quyền và dùng môi trường tách biệt. Xem [sự kiện của hai lượt lỗi](../labs/02/evidence/native/errors.json).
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

[publish-source.py](../labs/02/codepipeline/publish-source.py) đưa bốn template, [buildspec](../labs/02/codepipeline/buildspec.yml) và [script tham số](../labs/02/codepipeline/taskcat-config.py) lên nhánh `nt548/8d-devops` của **CodeCommit**. Nhánh này độc lập với GitHub. Ghi lại `$revision` khi lệnh thành công. Mỗi lần tái lập bắt đầu bằng một repo nguồn trống trong stack nền mới.

## 3. Khởi tạo pipeline và kiểm tra kết quả

Tạo [pipeline.yml](../labs/02/codepipeline/pipeline.yml) **có thể khởi chạy ngay**. Chỉ chạy một lần. Không đẩy thêm commit khi đang kiểm tra. Dừng nếu chưa đủ thời gian theo dõi và thu hồi.

Kiểm tra tên `$testStack` và `$target` trong CloudFormation. Nếu có stack trùng tên, dừng và xác minh chủ sở hữu. Buildspec tra ID theo tên cố định của stack thử rồi gọi xóa theo ID, kể cả khi Taskcat báo lỗi. Tránh chạy hai lần trên cùng tiền tố. Pipeline theo dõi thay đổi nhánh bằng `PollForSourceChanges`. Không cần thêm một quy tắc khởi chạy thứ hai.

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

Trong CodePipeline, chọn execution có commit trùng `$revision`. Cần trạng thái **Succeeded** ở cả Source, BuildAndTest và Deploy của cùng một execution. CodeBuild chạy cfn-lint rồi gọi Taskcat với `--no-delete`. Buildspec lấy ID stack thử, kiểm tra tên, lưu trạng thái tạo, xóa theo ID và chờ xóa xong. Taskcat phải trả về mã 0 và stack thử phải đạt `CREATE_COMPLETE` trước khi xóa. Chỉ khi đủ các điều kiện đó mới chuyển sang Deploy.

Lưu bản trích đã lọc của execution, log và các sự kiện CloudFormation trước khi dọn. Đối chiếu stack đích `$target` và ba stack con đã tạo xong.

Đợi cả hai EC2 vượt health checks và chuyển sang Online trong Systems Manager. [verify.py](../labs/01/scripts/verify.py) đọc các ID từ Outputs của stack đích, kiểm tra cấu hình bằng API và gửi lệnh thử kết nối qua SSM. Ở chế độ này có tám dòng PASS, gồm kết nối đến cổng SSH và địa chỉ IP đi ra qua NAT. Hai lần đăng nhập SSH thật là phép thử riêng trong [AWS.md](AWS.md#xác-minh-đường-ssh-và-dọn-tài-nguyên). Dùng đúng profile và Region của lượt Sydney. Xác minh dấu vân tay khóa máy chủ qua SSM trước khi chấp nhận kết nối. Chỉ tính đủ mười khi cả hai phiên chạy `id -un` đều trả về `ec2-user`.

```powershell
if ($env:LAB_OPERATOR_INSTANCE -or $env:LAB_OPERATOR_GROUP) { throw 'Use a clean shell without the Academy client' }
python labs/01/scripts/verify.py --stack $target --operator-cidr $cidr --region $region
```

### Đối chiếu một lượt chạy trước khi thu hồi

Chọn Execution ID có đúng SHA trên CodePipeline và chạy khi stack đích còn tồn tại. [verify-native.py](../labs/02/codepipeline/verify-native.py) chỉ đọc execution, action, build, log, stack và sự kiện CloudFormation. Script chấp nhận tối đa một lần thử lại riêng Deploy sau lỗi, với cùng cấu hình và cùng đối tượng BuildOutput trên S3. Bản trích ghi số lần thử lại và thời điểm bắt đầu cả hai lần.

```powershell
$execution = Read-Host 'CodePipeline execution ID'
$result = python "$dir/verify-native.py" --base $base --region $region --pipeline $pipeline --execution $execution --revision $revision
if ($LASTEXITCODE -ne 0) { throw 'Evidence check failed' }
$result | ConvertFrom-Json | Out-Null
New-Item -ItemType Directory -Force labs/02/evidence/native | Out-Null
$result | Set-Content "labs/02/evidence/native/$revision.json" -Encoding utf8NoBOM
```

Kết quả gồm SHA, thời điểm, ba trạng thái, ba dòng xác nhận của CodeBuild, sự kiện xóa xong stack thử và ba stack con ở đích. Trình đọc này dành cho lần tạo mới. Nó đối chiếu SourceOutput, BuildOutput, cấu hình Deploy và thứ tự các mốc, đọc tiếp khi CloudWatch phân trang. Nó không tải ZIP để tính băm, không chạy SSH và không thực hiện kiểm kê. Khi tái lập, lưu riêng bản tóm tắt những phần này như trong [bộ dữ liệu ngày 24/12](../labs/02/evidence/native/). Giữ bộ dữ liệu đã nộp nguyên vẹn.

### Lỗi đã gặp và cách xác định bước cần chạy lại

| Dấu hiệu đã ghi | Cách nhóm xử lý |
|---|---|
| Lượt 1 tạo được stack thử rồi gặp `DELETE_FAILED`. CloudTrail ghi `AccessDenied` ở `DeleteParameter` và `DescribeStacks`. | Kiểm tra Events, dọn đúng stack lỗi, bổ sung quyền xóa tham số đường dẫn cặp khóa. Chuyển sang `taskcat test run --no-delete`, sau đó xóa theo ID và chờ xóa xong. |
| Lượt 2 xóa xong stack thử nhưng pha BUILD vẫn thất bại. `DescribeStacks` không kèm tên bị từ chối. | Cho BuildRole đọc các stack trong Region để Taskcat lập báo cáo. `ParameterNotFound` ở lần này khác với lỗi thiếu quyền ở lượt 1. Chạy lượt 3 với cùng revision CodeCommit. |
| Deploy đầu tiên của lượt 3 gặp `CREATE_FAILED` ở Network rồi rollback. | Xem [sự kiện](../labs/02/evidence/native/role-failure.json), đối chiếu stack đích mới tạo. Sau `ROLLBACK_COMPLETE`, nhóm xóa đúng stack lỗi, chờ `DELETE_COMPLETE` và cập nhật stack nền để DeployRole được chuyển chính nó cho CloudFormation. Chọn Retry tại Deploy của cùng execution. |

Chỉ thử lại riêng Deploy khi nguồn, gói build và cấu hình triển khai vẫn đúng. Nếu mã nguồn hoặc buildspec thay đổi, chạy lại từ Source. Trạng thái `UPLOAD_ARTIFACTS` thành công riêng lẻ không đủ để kết luận BUILD thành công. Khi build bị ngắt, kiểm tra trực tiếp stack thử trước khi tạo lượt mới.

Lưu riêng kết quả mạng và thu hồi. Chỉ đưa dữ liệu đã che thông tin nhạy cảm vào `labs/02/evidence/native/`. Không đưa artifact thô, tham số, ID tài khoản, IP hay khóa vào Git. Giữ nguyên kết quả Academy cũ. Nếu thất bại, ghi đúng stage, thao tác và mã lỗi, rồi dọn phần đã tạo.

## 4. Thu hồi sau mỗi lần thử, kể cả khi lỗi

1. Kiểm tra lại tài khoản và Region. Ngừng ghi nguồn, đợi pipeline và CodeBuild ngừng thực thi. Xác nhận từng tài nguyên qua Events, Tags và Resources của chính stack vừa tạo.
2. Trong CloudFormation, xóa stack pipeline `$pipeStack` trước để ngăn chạy lại. Xóa stack đích `$target` và stack thử `$testStack` nếu còn. Đợi các stack và stack con về DELETE_COMPLETE. Giữ stack nền và các role trong lúc dọn.
3. Kiểm tra EC2, volume, VPC, NAT Gateway và EIP của lần chạy. Nếu có DELETE_FAILED, xem Events và xử lý đúng tài nguyên đang vướng. Tránh xóa theo tên gần giống.
4. Sau khi lưu minh chứng, mở đúng bucket từ `$values.ArtifactBucket` ở stack nền và dọn đối tượng của bài. Xóa stack `$base` để dọn bucket, repo CodeCommit tạm, log group, profile và role do mẫu tạo. Kiểm kê lại trên Console và theo dõi Billing vì chi phí có thể cập nhật trễ.

## Nếu đã có role và bucket phù hợp

Có thể bỏ qua mẫu personal.yml khi chủ tài khoản cấp sẵn tài nguyên tương đương. [pipeline.yml](../labs/02/codepipeline/pipeline.yml) nhận `RepositoryName`, `ArtifactBucket`, `PipelineRoleArn`, `BuildRoleArn`, `DeployRoleArn`, `InstanceProfile`, `LambdaRoleName`, `TargetStackName`, `OperatorCidr` và `OperatorPublicKey`. Dùng tên role Lambda ở đường dẫn gốc, tên instance profile và ba ARN đúng loại dịch vụ. Giới hạn `iam:PassRole` theo role đích và dịch vụ. Với phương án này phải tự cấp đầu vào thay cho `$outputs` và chỉ dọn tài nguyên mới do bài tạo.

Tài liệu AWS về [quyền CodePipeline](https://docs.aws.amazon.com/codepipeline/latest/userguide/how-to-custom-role.html), [role CodeBuild](https://docs.aws.amazon.com/codebuild/latest/userguide/setting-up-service-role.html), [ủy quyền cho dịch vụ](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_use_passrole.html) và [role CloudFormation](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-iam-servicerole.html).

Đối chiếu thêm [thử lại một giai đoạn](https://docs.aws.amazon.com/codepipeline/latest/userguide/stage-retry.html), [cấu hình action CloudFormation](https://docs.aws.amazon.com/codepipeline/latest/userguide/action-reference-CloudFormation.html) và [phân trang log](https://docs.aws.amazon.com/cli/latest/reference/logs/get-log-events.html).

