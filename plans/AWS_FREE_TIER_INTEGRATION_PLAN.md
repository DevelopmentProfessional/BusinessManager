# AWS Free-Tier Infrastructure Integration Plan

**Document Status:** Architectural Proposal & Roadmap  
**Location:** `plans/AWS_FREE_TIER_INTEGRATION_PLAN.md`  
**Purpose:** Implementation blueprint to integrate high-value, zero-cost AWS services and free-tier allowances into BusinessManager, featuring a dedicated management dashboard on the Company Manager portal.

---

## 1. Selected Services & Free Allowances

| # | AWS Service | Free Tier / Zero-Cost Provision | Application Integration Point | Portal Surface |
|---|---|---|---|---|
| **1** | **AWS Systems Manager (SSM) Session Manager** | Permanently Free | Browser-based, secure terminal access to the EC2 instance without opening Port 22 or distributing SSH key pairs. | Company Manager (Admin Only) |
| **2** | **CloudWatch Alarms & Monitoring** | 10 Free Metric Alarms (Permanently Free) | Instance health alerts, auto-recovery alarm, and API response status check alerts. | Company Manager Dashboard & SNS Email |
| **4** | **AWS Certificate Manager (ACM)** | 100% Free for CloudFront & ALB | Public SSL/TLS certificates for custom tenant domains or central domains (`*.vadpivi.com`) with automated renewal. | CloudFront CDN & Infrastructure |
| **5** | **Amazon SES (Simple Email Service)** | 62,000 Outbound Emails / Month (From EC2) | Transactional email delivery for verification codes, appointment reminders, and POS PDF receipts. | Backend Email Gateway & Company Settings |
| **6** | **Amazon CloudShell & AWS Operations Console** | Free Browser Shell & SSM Integration | Dedicated Company Manager operations view for administrators to monitor EC2 health, CodeDeploy events, and system services. | Company Manager Portal (`company-portal`) |
| **7** | **AWS Backup for RDS PostgreSQL** | Free Backup Storage up to 100% of DB Size (< 20 GB) | Automated daily snapshots and point-in-time recovery for the managed multi-tenant PostgreSQL RDS database. | Company Manager Database Operations Panel |

---

## 2. Dedicated Company Manager Integration: "AWS Operations Hub"

To provide administrators with operational visibility without requiring direct access to the AWS Root account, the `company-portal` will feature an **AWS Operations Hub** page backed by scoped IAM endpoints in `company-api`.

### 2.1 Proposed UI Architecture (`company-portal/src/pages/AwsOperations.jsx`)

```
┌────────────────────────────────────────────────────────────────────────┐
│                   COMPANY MANAGER: AWS OPERATIONS HUB                  │
├────────────────────────────────────────────────────────────────────────┤
│ [1. EC2 & SSM Session Status]                                          │
│   • Instance State: Running (ip-172-31-22-184 / us-east-1)             │
│   • SSM Agent: Online & Connected                                      │
│   • Action: [ Launch Web Console Terminal (SSM) ]                     │
├────────────────────────────────────────────────────────────────────────┤
│ [2. CloudWatch Health & Alarms (Free Tier: 10 Alarms)]                 │
│   • EC2 Hardware Status: OK (Auto-Recovery Armed)                      │
│   • Staff API Health (/health): 200 OK                                 │
│   • Alarm 1: EC2 StatusCheckFailed_System -> Auto-Reboot               │
│   • Alarm 2: API 5xx Error Rate > 5% -> Send SNS Email                 │
├────────────────────────────────────────────────────────────────────────┤
│ [4. SSL / Domain Status (ACM + CloudFront)]                            │
│   • Certificate: *.vadpivi.com (Issued by Amazon, Auto-Renewing)       │
│   • Status: Active | Valid Through: Apr 2027                           │
├────────────────────────────────────────────────────────────────────────┤
│ [5. Amazon SES Transactional Email Quota]                             │
│   • Monthly Quota: 62,000 free emails                                  │
│   • Sent this Month: 420 emails (0.7% consumed)                        │
│   • Delivery Status: Healthy / Verified Sender Active                  │
├────────────────────────────────────────────────────────────────────────┤
│ [7. Database Snapshots & Backup (< 20 GB Free Backup Storage)]         │
│   • Database Size: 2.1 GB / 20 GB Free Quota (10.5% Used)              │
│   • Automated Daily Backup: Enabled (Retention: 7 days)                │
│   • Latest Snapshot: Today at 03:00 UTC (Consistent)                   │
│   • Action: [ Create Manual Snapshot ]                                 │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Implementation Steps & Backend Wiring

### Phase 1: Amazon SES Transactional Gateway (COMPLETED & ACTIVE)
- **Status:** Already integrated in `staff-api/email_delivery.py`, `staff-api/routers/company_registration.py`, and `client-api/email_delivery.py`.
- **Next Enhancement:** Surface current month SES sending volume and bounce metrics on the Company Manager dashboard.

### Phase 2: RDS Snapshot & Database Backup Monitoring (#7)
- **Scope:** Free storage is 100% of provisioned DB size (up to 20 GB).
- **Backend API:** Add endpoint `GET /api/v1/company-management/infrastructure/database-backup` in `company-api`:
  - Queries AWS RDS API for allocated storage, current storage consumed, and snapshot list.
  - Returns backup retention status and storage headroom.

### Phase 3: CloudWatch Alarms & Health Telemetry (#2)
- **Scope:** 10 free metric alarms.
- **Actions:**
  - Create standard CloudWatch alarm for EC2 status failure with automated reboot (`arn:aws:automate:us-east-1:ec2:recover`).
  - Add API endpoint in `company-api` to read alarm state using `boto3.client('cloudwatch')`.

### Phase 4: SSM Session Manager Launcher (#1 & #6)
- **Scope:** Free web terminal access.
- **Integration:**
  - Ensure the EC2 IAM instance profile includes `AmazonSSMManagedInstanceCore`.
  - In `company-portal`, provide a direct link to AWS Systems Manager Session Manager URL for the instance:
    `https://console.aws.amazon.com/systems-manager/session-manager/{instance-id}?region=us-east-1`
  - Allows the company owner to launch terminal access directly from the management console.
