"""Creates the queue and the parameters in the pretend AWS. In the real one, OpenTofu and a person do this."""

import os
import secrets

import boto3

boto3.client("sqs").create_queue(QueueName="niryat-jobs")
store = boto3.client("ssm")
parameters = {"database_url": os.environ["DATABASE_URL"], "jwt_secret": secrets.token_urlsafe(48)}
for name, value in parameters.items():
    store.put_parameter(Name=f"/niryat/local/{name}", Value=value, Type="SecureString", Overwrite=True)
print("The queue and", len(parameters), "parameters exist.")
