"""Creates the same 5 DynamoDB tables (and the proof bucket) as template.yaml inside moto, for local dev."""
import boto3

TABLES = {
    "Users": ("user_id", []),
    "Cases": ("case_id", [("by_reporter", "reporter_id", "created")]),
    "Resources": ("resource_id", [("by_owner", "owner_id", None)]),
    "Deliveries": ("delivery_id", [("by_volunteer", "volunteer_id", "created")]),
    "Notifications": (("user_id", "nid"), []),
}


def create_tables():
    ddb = boto3.resource("dynamodb")
    for name, (key, indexes) in TABLES.items():
        key, sort = key if isinstance(key, tuple) else (key, None)
        attrs = {key: "S"}
        if sort:
            attrs[sort] = "S"
        gsis = []
        for index, hash_key, range_key in indexes:
            attrs[hash_key] = "S"
            schema = [{"AttributeName": hash_key, "KeyType": "HASH"}]
            if range_key:
                attrs[range_key] = "N"
                schema.append({"AttributeName": range_key, "KeyType": "RANGE"})
            gsis.append({"IndexName": index, "KeySchema": schema, "Projection": {"ProjectionType": "ALL"}})
        kwargs = {"TableName": name, "BillingMode": "PAY_PER_REQUEST",
                  "KeySchema": [{"AttributeName": key, "KeyType": "HASH"}]
                  + ([{"AttributeName": sort, "KeyType": "RANGE"}] if sort else []),
                  "AttributeDefinitions": [{"AttributeName": k, "AttributeType": t} for k, t in attrs.items()]}
        if gsis:
            kwargs["GlobalSecondaryIndexes"] = gsis
        ddb.create_table(**kwargs)


def create_proof_bucket(name):
    s3 = boto3.client("s3")
    region = s3.meta.region_name
    if region == "us-east-1":
        s3.create_bucket(Bucket=name)
    else:
        s3.create_bucket(Bucket=name, CreateBucketConfiguration={"LocationConstraint": region})
