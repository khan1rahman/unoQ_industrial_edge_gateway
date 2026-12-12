# AWS IoT Core Credentials Setup

1. In the **AWS IoT Core Console**, create a **Thing** (e.g., `unoq_gateway_01`).
2. Generate/download the device certificate bundle:
   - `AmazonRootCA1.pem`
   - `*-certificate.pem.crt`
   - `*-private.pem.key`
   - `*-public.pem.key`
3. Attach an IoT Policy allowing `iot:Connect`, `iot:Publish`, `iot:Subscribe`, `iot:Receive` on `unoq/unoq_gateway_01/*` and activate the certificate.
4. Copy the templates from `aws_secrets_templates/` into `aws_secrets/` (already excluded from Git in `.gitignore`) and paste your real certificates, keys, and AWS IoT ATS endpoint:
   - `aws_secrets/AmazonRootCA1.pem`
   - `aws_secrets/device.pem.crt`
   - `aws_secrets/private.pem.key`
   - `aws_secrets/public.pem.key`
   - `aws_secrets/aws_iot.env`
