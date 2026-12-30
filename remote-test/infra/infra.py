#!/usr/bin/env python3
"""Create, show or update the remote-test server. Usage: infra.py create | status | update-scripts.

Isolation: its own VPC (no peering), a security group with no inbound rules, an instance role with SSM only. Code and
output go over SSH inside an SSM session (no open port). IMDSv2, encrypted disk, stops itself when idle.
"""
import base64
import gzip
import json
import os
import subprocess
import sys
import time

import boto3

PROFILE = os.environ.get("RT_PROFILE", "devx-consultancy-admin")
REGION = os.environ.get("RT_REGION", "ap-south-1")
TYPE = os.environ.get("RT_TYPE", "c7i.2xlarge")
DISK_GB = int(os.environ.get("RT_DISK_GB", "50"))  # 50 GB is enough for Base (Pratham, 26/12)
NAME = "remote-test"
TAGS = [{"Key": "Name", "Value": NAME}, {"Key": "purpose", "Value": "remote test runs - Pratham 25-12-2026"},
        {"Key": "Environment", "Value": "test"}, {"Key": "Department", "Value": "companyOS"}, {"Key": "CreatedBy", "Value": "pratham"}]  # org policy needs the last three
HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.expanduser(os.environ.get("RT_CONFIG", "~/.config/remote-test/config.json"))
BOOTSTRAP = os.environ.get("RT_BOOTSTRAP", "bootstrap.sh")

s = boto3.Session(profile_name=PROFILE, region_name=REGION)
ec2, iam, s3, ssm = s.client("ec2"), s.client("iam"), s.client("s3"), s.client("ssm")
ACCOUNT = s.client("sts").get_caller_identity()["Account"]
KEY = os.path.expanduser("~/.config/remote-test/id_ed25519")  # stays on this Mac; only the .pub goes to the server


def tagspec(kind):
    return [{"ResourceType": kind, "Tags": TAGS}]


def find(kind, key="tag:Name"):
    f = [{"Name": key, "Values": [NAME]}]
    if kind == "vpc":
        r = ec2.describe_vpcs(Filters=f)["Vpcs"]
        return r[0]["VpcId"] if r else None
    if kind == "instance":
        r = [i for res in ec2.describe_instances(Filters=f + [{"Name": "instance-state-name", "Values": ["pending", "running", "stopping", "stopped"]}])["Reservations"] for i in res["Instances"]]
        return r[0] if r else None


def network():
    vpc = find("vpc")
    if vpc:
        sub = ec2.describe_subnets(Filters=[{"Name": "vpc-id", "Values": [vpc]}])["Subnets"][0]["SubnetId"]
        sg = ec2.describe_security_groups(Filters=[{"Name": "vpc-id", "Values": [vpc]}, {"Name": "group-name", "Values": [NAME]}])["SecurityGroups"][0]["GroupId"]
        return vpc, sub, sg
    vpc = ec2.create_vpc(CidrBlock="10.77.0.0/16", TagSpecifications=tagspec("vpc"))["Vpc"]["VpcId"]
    ec2.get_waiter("vpc_available").wait(VpcIds=[vpc])
    igw = ec2.create_internet_gateway(TagSpecifications=tagspec("internet-gateway"))["InternetGateway"]["InternetGatewayId"]
    ec2.attach_internet_gateway(InternetGatewayId=igw, VpcId=vpc)
    sub = ec2.create_subnet(VpcId=vpc, CidrBlock="10.77.1.0/24", AvailabilityZone=REGION + "a", TagSpecifications=tagspec("subnet"))["Subnet"]["SubnetId"]
    ec2.modify_subnet_attribute(SubnetId=sub, MapPublicIpOnLaunch={"Value": True})
    rt = ec2.create_route_table(VpcId=vpc, TagSpecifications=tagspec("route-table"))["RouteTable"]["RouteTableId"]
    ec2.create_route(RouteTableId=rt, DestinationCidrBlock="0.0.0.0/0", GatewayId=igw)
    ec2.associate_route_table(RouteTableId=rt, SubnetId=sub)
    sg = ec2.create_security_group(GroupName=NAME, Description="remote-test: no inbound", VpcId=vpc, TagSpecifications=tagspec("security-group"))["GroupId"]
    return vpc, sub, sg


SSM_ONLY = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Resource": "*", "Action": [
    "ssm:UpdateInstanceInformation", "ssm:ListInstanceAssociations", "ssm:ListAssociations", "ssm:DescribeAssociation",
    "ssm:UpdateInstanceAssociationStatus", "ssm:UpdateAssociationStatus", "ssm:GetDocument", "ssm:DescribeDocument",
    "ssmmessages:CreateControlChannel", "ssmmessages:CreateDataChannel", "ssmmessages:OpenControlChannel",
    "ssmmessages:OpenDataChannel", "ec2messages:AcknowledgeMessage", "ec2messages:DeleteMessage", "ec2messages:FailMessage",
    "ec2messages:GetEndpoint", "ec2messages:GetMessages", "ec2messages:SendReply"]}]}


def role():
    trust = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": "ec2.amazonaws.com"}, "Action": "sts:AssumeRole"}]}
    try:
        iam.get_role(RoleName=NAME)
    except iam.exceptions.NoSuchEntityException:
        iam.create_role(RoleName=NAME, AssumeRolePolicyDocument=json.dumps(trust), Description="remote-test server: SSM only", Tags=TAGS)
    iam.put_role_policy(RoleName=NAME, PolicyName="ssm-agent-only", PolicyDocument=json.dumps(SSM_ONLY))
    try:  # older setup used the managed policy, which also allows ssm:GetParameter(s) on every parameter
        iam.detach_role_policy(RoleName=NAME, PolicyArn="arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore")
    except iam.exceptions.NoSuchEntityException:
        pass
    try:
        iam.get_instance_profile(InstanceProfileName=NAME)
    except iam.exceptions.NoSuchEntityException:
        iam.create_instance_profile(InstanceProfileName=NAME, Tags=TAGS)
        iam.add_role_to_instance_profile(InstanceProfileName=NAME, RoleName=NAME)
        time.sleep(12)  # instance profile needs a moment before EC2 sees it
    return NAME


def user_data():
    b = lambda p: base64.b64encode(open(os.path.join(HERE, "..", "server", p), "rb").read()).decode()
    pub = open(KEY + ".pub").read().strip()
    return (open(os.path.join(HERE, "..", "server", BOOTSTRAP)).read()
            .replace("__JOB__", b("job.sh")).replace("__IDLE_STOP__", b("idle-stop.sh")).replace("__SAMPLE__", b("sample.sh")).replace("__PUBKEY__", pub))


def ensure_key():
    if not os.path.exists(KEY):
        os.makedirs(os.path.dirname(KEY), exist_ok=True)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "remote-test", "-f", KEY], check=True)


def create():
    inst = find("instance")
    if inst:
        print("already there:", inst["InstanceId"], inst["State"]["Name"])
        return save(inst["InstanceId"])
    vpc, sub, sg = network()
    prof = role()
    ensure_key()
    ami = ssm.get_parameter(Name="/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id")["Parameter"]["Value"]
    r = ec2.run_instances(
        ImageId=ami, InstanceType=TYPE, MinCount=1, MaxCount=1, SubnetId=sub, SecurityGroupIds=[sg],
        IamInstanceProfile={"Name": prof}, UserData=gzip.compress(user_data().encode()), InstanceInitiatedShutdownBehavior="stop",
        MetadataOptions={"HttpTokens": "required", "HttpEndpoint": "enabled", "HttpPutResponseHopLimit": 1},
        BlockDeviceMappings=[{"DeviceName": "/dev/sda1", "Ebs": {"VolumeSize": DISK_GB, "VolumeType": "gp3", "Encrypted": True, "DeleteOnTermination": True}}],
        TagSpecifications=tagspec("instance") + tagspec("volume"))
    iid = r["Instances"][0]["InstanceId"]
    print("created", iid, "vpc", vpc, "sg", sg)
    return save(iid)


def save(iid):
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    cfg = {"profile": PROFILE, "region": REGION, "instance_id": iid, "key": KEY, "allow_bsc": True}
    if os.path.exists(CONFIG):
        cfg["allow_bsc"] = json.load(open(CONFIG)).get("allow_bsc", True)
    json.dump(cfg, open(CONFIG, "w"), indent=2)
    print("config written:", CONFIG)


def update_scripts():
    """Push run-job.sh and idle-stop.sh to the running server (after a change), through SSM."""
    iid = json.load(open(CONFIG))["instance_id"]
    b = lambda p: base64.b64encode(open(os.path.join(HERE, "..", "server", p), "rb").read()).decode()
    # write to a temp file and rename: a running job keeps reading its own copy
    cmds = [f"echo '{b(n)}' | base64 -d > /opt/remote-test/.{n}.new && chmod 755 /opt/remote-test/.{n}.new && mv -f /opt/remote-test/.{n}.new /opt/remote-test/{n}"
            for n in ("job.sh", "idle-stop.sh")]
    c = ssm.send_command(InstanceIds=[iid], DocumentName="AWS-RunShellScript", Parameters={"commands": cmds})["Command"]["CommandId"]
    time.sleep(5)
    print(ssm.get_command_invocation(CommandId=c, InstanceId=iid)["Status"])


def status():
    inst = find("instance")
    print(json.dumps({"instance": inst and inst["InstanceId"], "state": inst and inst["State"]["Name"], "type": inst and inst["InstanceType"]}, indent=2))


if __name__ == "__main__":
    {"create": create, "status": status, "update-scripts": update_scripts}[sys.argv[1] if len(sys.argv) > 1 else "status"]()
