# Deployment options comparison

Cost figures below are **rough estimates to verify on the provider pricing
pages**. They assume an always-on, small, single-region student environment;
the cloud ranges are illustrative USD/month estimates, not quotes. They exclude
tax, support plans, unusual traffic, backups beyond small defaults, and regional
price differences. Add the actual region and resource sizes to the AWS Pricing
Calculator before creating resources.

| Concern | Team laptop + self-hosted runner + Compose | One AWS EC2 VM + Compose | ECS Fargate + RDS + Amazon MQ |
| --- | --- | --- | --- |
| Cost | **$0 incremental cloud cost**; electricity, internet, and laptop wear remain | **Rough estimate: $40-100/month** for a small always-on VM, disk, and basic network use; verify on [EC2 pricing](https://aws.amazon.com/ec2/pricing/on-demand/) and [EBS pricing](https://aws.amazon.com/ebs/pricing/) | **Rough estimate: $150-400/month** for small always-on tasks, single-AZ PostgreSQL, RabbitMQ broker, and ingress/networking; verify each service below and with the [AWS Pricing Calculator](https://calculator.aws/) |
| Scaling | Manual; constrained by laptop CPU/RAM and home or campus network | Vertical resizing; Compose replica behavior and host capacity need manual work | ECS can scale tasks; database and broker scaling remain separate choices and may require changes |
| Availability and risk | Laptop, Docker Desktop, network, and interactive runner availability are single points of failure | One VM and its disk/network remain single points of failure unless extra recovery infrastructure is added | Managed components reduce host maintenance; single-AZ choices still have availability risk and do not create app-level correctness automatically |
| Operations effort | Lowest setup cost; owner must keep laptop and Docker Desktop available and maintain the runner | Must patch and secure OS, Docker, firewall, backups, and monitoring | More cloud configuration, IAM, networking, secrets, and service monitoring; less host maintenance |
| Rollback story | Implemented PowerShell script checks out last-good SHA in a temporary worktree and rebuilds; database downgrade is not performed | Same Compose/worktree method can be used after adapting state storage and runner | Requires image/tag based rollout and migration compatibility; current PowerShell worktree deployment is not an ECS deployment plan |
| Fit for this project | Best for the course brief and already implemented local pipeline; not production resilient | Useful deployment-learning step while retaining Compose; still a single host | Closest to a production-style managed design, but highest cost and setup for a short student project |

## Recommendation

For the course submission, use the laptop deployment because it matches the
brief and is already implemented and documented. For a real public launch,
do not expose the laptop stack. First validate money invariants, backups,
secrets, monitoring, and recovery; then evaluate a managed deployment with
multi-AZ database/broker requirements and a reviewed migration/rollback plan.

## Pricing pages to verify (TODO)

- TODO verify region, task sizes, and monthly hours: [ECS pricing](https://aws.amazon.com/ecs/pricing/) and [Fargate pricing](https://aws.amazon.com/fargate/pricing/).
- TODO verify engine, class, storage, backups, and single-/Multi-AZ selection: [RDS for PostgreSQL pricing](https://aws.amazon.com/rds/postgresql/pricing/).
- TODO verify supported RabbitMQ broker class and deployment mode: [Amazon MQ pricing](https://aws.amazon.com/amazon-mq/pricing/).
- TODO include load balancer, public IPv4, NAT, logs, and transfer where applicable: [Elastic Load Balancing pricing](https://aws.amazon.com/elasticloadbalancing/pricing/), [VPC pricing](https://aws.amazon.com/vpc/pricing/), and [data transfer pricing](https://aws.amazon.com/ec2/pricing/on-demand/#Data_Transfer).
