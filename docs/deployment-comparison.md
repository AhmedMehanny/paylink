# Deployment options comparison

This comparison describes three deployment shapes for the PayLink stack. The
AWS columns are architectural options, not deployed environments or quotes.
No AWS monthly total is stated because the project has not selected a region,
instance sizes, availability zones, storage, traffic, retention, or transfer
assumptions. Build an estimate with those inputs in the [AWS Pricing
Calculator](https://calculator.aws/) before treating a cost as actionable.

| Concern | Team laptop + self-hosted runner + Compose | One AWS EC2 VM + Compose | ECS Fargate + RDS + Amazon MQ |
| --- | --- | --- | --- |
| Cost | No AWS service charge for the local stack; electricity, internet, hardware, and laptop upkeep still have costs. | Depends on region, instance and EBS sizes, snapshots, public IPv4, and data transfer. Estimate those inputs in the calculator. | Depends on region, task CPU and memory, task count and hours, RDS class and AZs, broker size, load balancer, networking, logs, and transfer. Estimate each service together. |
| Scaling | Manual and constrained by laptop CPU/RAM and the available network. | Vertical resizing is possible; host capacity and Compose operations remain the team's responsibility. | ECS can scale tasks; database and broker capacity are separate choices and may require application changes. |
| Availability and risk | Laptop, Docker Desktop, network, and interactive runner are single points of failure. | One VM and its disk/network remain single points of failure without extra recovery infrastructure. | Managed components reduce host maintenance; single-AZ choices still have availability risk and do not guarantee application-level correctness. |
| Operations effort | Lowest setup overhead; the owner must keep the laptop and Docker Desktop available and maintain the runner. | The team patches and secures the OS, Docker, firewall, backups, and monitoring. | Requires more cloud configuration, IAM, networking, secrets, and service monitoring, with less host maintenance. |
| Rollback | The implemented PowerShell script checks out the last-good SHA in a temporary worktree and rebuilds; it does not downgrade the database. | The same Compose/worktree method could be adapted, but durable state and runner behavior need design. | Requires image/tag rollout and migration compatibility; the current PowerShell worktree deployment is not an ECS deployment plan. |
| Fit for this project | Matches the course brief and the implemented local pipeline. | A deployment-learning step while retaining Compose, with a single-host failure domain. | A managed-service architecture, with the highest configuration effort and service count. |

## Recommendation

For the course submission, use the local Compose deployment because it matches
the brief and the repository's current pipeline. Do not expose the laptop stack
as a public production service. A public launch would first need reviewed
secrets handling, backups, monitoring, money-invariant checks, and a recovery
plan. Evaluate a managed design only after selecting capacity and availability
requirements.

## Estimate inputs and pricing references

Create a dated estimate in the public calculator and save its exported PDF or
CSV with the report if the team chooses to present a numeric comparison. Record
the region, operating hours, compute sizes, storage and backup amounts,
availability-zone choices, traffic assumptions, and any free-tier or discount
assumptions. The service pricing pages explain the configurable cost drivers:

- [Amazon EC2 On-Demand](https://aws.amazon.com/ec2/pricing/on-demand/)
- [Amazon EBS](https://aws.amazon.com/ebs/pricing/)
- [AWS Fargate](https://aws.amazon.com/fargate/pricing/)
- [Amazon RDS for PostgreSQL](https://aws.amazon.com/rds/postgresql/pricing/)
- [Amazon MQ](https://aws.amazon.com/amazon-mq/pricing/)
- [Elastic Load Balancing](https://aws.amazon.com/elasticloadbalancing/pricing/)
- [Amazon VPC](https://aws.amazon.com/vpc/pricing/)
