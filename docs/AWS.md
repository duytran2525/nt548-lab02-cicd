# Terraform và CloudFormation trên AWS

Hai bản hạ tầng dùng cùng sơ đồ và bộ kiểm thử.

- Module mạng tạo VPC `10.54.0.0/16`, subnet public `10.54.1.0/24`, subnet private `10.54.2.0/24`, IGW, NAT Gateway, Elastic IP và route tables.
- Module bảo mật giới hạn SSH vào máy public theo một IPv4 `/32`. Máy private chỉ nhận SSH từ security group của máy public. VPC default group bỏ toàn bộ luật. CloudFormation dùng Lambda custom resource để cập nhật chính default group do VPC tạo.
- Module máy chạy hai EC2 Amazon Linux 2023, cùng AZ, IMDSv2 và gp3 mã hóa. Chỉ EC2 public có địa chỉ IPv4 public.

Cần AWS CLI, Terraform 1.12.x, Python 3.12 và profile AWS còn hiệu lực. Chạy lệnh dưới đây từ thư mục gốc repo bằng PowerShell 7. Tạo khóa SSH riêng cho hai lab và giữ khóa bí mật ở máy. Thay CIDR tài liệu và đường dẫn khóa public bằng thông tin thực tế. Kiểm tra tín dụng, quota NAT Gateway, quyền EC2, Systems Manager và CloudFormation trước khi tạo. Role Lambda phải có trust cho `lambda.amazonaws.com` cùng quyền đọc và thu hồi rule của security group. Chạy lần lượt các phương án để giảm thời gian tính phí NAT.

```powershell
$env:AWS_PROFILE = 'nt548'
$env:AWS_DEFAULT_REGION = 'us-east-1'
$cidr = '203.0.113.20/32'
$publicKey = (Get-Content "$HOME/.ssh/nt548-labs.pub" -Raw).Trim()
aws sts get-caller-identity | Out-Null
New-Item -ItemType Directory -Force labs/.local | Out-Null
$lab = (Resolve-Path labs/.local).Path
@{
  operator_cidr = $cidr
  operator_public_key = $publicKey
  instance_profile_name = 'LabInstanceProfile'
} | ConvertTo-Json | Set-Content "$lab/terraform.tfvars.json" -Encoding utf8NoBOM
```

### Lab 1.1 · Terraform

```powershell
terraform -chdir=labs/01/terraform init
terraform -chdir=labs/01/terraform fmt -check -recursive
terraform -chdir=labs/01/terraform validate
terraform -chdir=labs/01/terraform test
terraform -chdir=labs/01/terraform plan "-var-file=$lab/terraform.tfvars.json" "-state=$lab/terraform.tfstate" "-out=$lab/terraform.tfplan"
terraform -chdir=labs/01/terraform apply "-state=$lab/terraform.tfstate" "$lab/terraform.tfplan"
terraform -chdir=labs/01/terraform output -json "-state=$lab/terraform.tfstate" |
  Set-Content "$lab/terraform-outputs.json" -Encoding utf8NoBOM
python labs/01/scripts/verify.py --terraform-outputs "$lab/terraform-outputs.json" --operator-cidr "$cidr"
```

Trước khi chạy bộ kiểm thử, đợi hai EC2 báo Running và Online trong Systems Manager. Bộ test kiểm tra VPC, subnet, IGW, NAT, route table, luật security group, EC2, SSH từ public tới private và địa chỉ outbound của máy private. Sau khi thu kết quả, xem `terraform plan -destroy` với đúng state và var-file rồi áp dụng plan đó để giải phóng NAT và Elastic IP.

### Lab 1.2 · CloudFormation

Dùng một S3 bucket private đã tạo, cùng region và có quyền package, ghi và đọc template con. Tên bucket dưới đây là biến đầu vào.

```powershell
$bucket = '<private-lab-bucket>'
aws cloudformation package --template-file labs/01/cloudformation/template.yml --s3-bucket "$bucket" `
  --s3-prefix nt548/nested --output-template-file "$lab/packaged.yml"
aws cloudformation deploy --stack-name nt548-lab-cfn --template-file "$lab/packaged.yml" `
  --capabilities CAPABILITY_AUTO_EXPAND --parameter-overrides "OperatorCidr=$cidr" "OperatorPublicKey=$publicKey"
# Wait for both EC2 instances to become Online in Systems Manager.
python labs/01/scripts/verify.py --stack nt548-lab-cfn --operator-cidr "$cidr"
```

Xem trạng thái các stack con trong CloudFormation. Sau khi ghi nhận kết quả, xóa stack `nt548-lab-cfn` và đợi `stack-delete-complete` để kiểm tra NAT đã được dọn. Có thể giữ bucket artifact riêng nếu dùng tiếp ở Lab 2.


### Xác minh đường SSH và dọn tài nguyên

Ở chế độ cá nhân, `verify.py` kiểm tra tám mục, kể cả kết nối tới cổng 22 và đường ra HTTPS. Hai dòng đăng nhập SSH chỉ xuất hiện khi có máy khách thử nghiệm ngoài VPC và hai biến `LAB_OPERATOR_INSTANCE`, `LAB_OPERATOR_GROUP` do quy trình Academy cấp. Không trỏ hai biến này vào máy dùng chung. Trong phép thử này chương trình cấp tạm một quy tắc egress rồi thu hồi ở cuối. Khi thao tác tay, thực hiện hai phiên riêng với cùng cặp khóa và đối chiếu khóa máy chủ.

```bash
ssh -i "$SSH_KEY" -o IdentitiesOnly=yes "ec2-user@$PUBLIC_IP" 'id -un'
ssh -i "$SSH_KEY" -o IdentitiesOnly=yes   -o "ProxyCommand=ssh -o IdentitiesOnly=yes -i $SSH_KEY -W %h:%p ec2-user@$PUBLIC_IP"   "ec2-user@$PRIVATE_IP" 'id -un'
```

Hai phiên phải trả về `ec2-user`. Thay các biến bằng địa chỉ của đúng lượt thử và đường dẫn khóa cá nhân, giữ khóa trên máy khách. Không đưa tệp khóa vào repo. Lưu các dòng xác nhận đã bỏ định danh trước khi dọn. Dùng lệnh cho đúng phương án đã chạy, kiểm tra state, tài khoản và tên stack trước khi xác nhận.

```powershell
terraform -chdir=labs/01/terraform plan -destroy "-var-file=$lab/terraform.tfvars.json" "-state=$lab/terraform.tfstate" "-out=$lab/remove.tfplan"
terraform -chdir=labs/01/terraform apply "-state=$lab/terraform.tfstate" "$lab/remove.tfplan"
terraform -chdir=labs/01/terraform state list "-state=$lab/terraform.tfstate"
```

```powershell
aws cloudformation delete-stack --stack-name nt548-lab-cfn
aws cloudformation wait stack-delete-complete --stack-name nt548-lab-cfn
```

Đối chiếu VPC, EC2, NAT, EIP và các stack con với danh sách trước khi chạy. Trong bucket riêng, xóa đúng đối tượng vừa đóng gói khi chúng không còn được stack nào sử dụng. Giữ lại state nếu lệnh dọn thất bại.
