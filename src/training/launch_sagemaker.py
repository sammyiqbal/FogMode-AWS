"""Launch SageMaker AI CPU training job (script mode) for Clear Air Window LightGBM quantile models.

Uses:
- src/training/train.py
- src/training/requirements.txt (lightgbm, pandas, pyarrow, scikit-learn)
- Input channels: s3://<bucket>/clean/train/ and s3://<bucket>/clean/val/
- Output: s3://<bucket>/models/sagemaker/ (model.tar.gz)
- Instance: ml.m5.large (CPU only, no GPU cost)
"""

from __future__ import annotations

import os
from dotenv import load_dotenv
import sagemaker
from sagemaker.sklearn.estimator import SKLearn


def main() -> None:
    load_dotenv()
    bucket = os.environ["S3_BUCKET"]
    region = os.environ.get("AWS_REGION", "ap-south-1")
    role_arn = os.environ.get(
        "SAGEMAKER_ROLE_ARN",
        "arn:aws:iam::972858649798:role/caw-sagemaker-training-role",
    )

    sess = sagemaker.Session(boto_session=sagemaker.Session().boto_session)
    est = SKLearn(
        entry_point="train.py",
        source_dir="src/training",
        framework_version="1.2-1",
        instance_type="ml.m5.large",
        instance_count=1,
        role=role_arn,
        sagemaker_session=sess,
        hyperparameters={
            "quantiles": "0.1,0.5,0.9",
            "num_leaves": 63,
            "learning_rate": 0.05,
        },
        output_path=f"s3://{bucket}/models/sagemaker/",
        base_job_name="clear-air-window-lgbm",
        tags=[{"Key": "project", "Value": "clear-air-window"}],
    )
    print(f"Launching SageMaker SKLearn training job in {region} using {role_arn}...")
    est.fit(
        {
            "train": f"s3://{bucket}/clean/train/",
            "val": f"s3://{bucket}/clean/val/",
        }
    )
    print(f"Training complete! Model artifact: {est.model_data}")


if __name__ == "__main__":
    main()
