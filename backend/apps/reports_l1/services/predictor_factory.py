"""Chọn bộ suy luận theo `model_type`. Mỗi model chạy độc lập, không kết hợp kết quả với nhau."""
from .deep_predictors import NBeatsxPredictor, TFTPredictor
from .local_predictor import LocalTrendPredictor

PREDICTORS = {
    "LGBM_14DAY": LocalTrendPredictor,
    NBeatsxPredictor.model_type: NBeatsxPredictor,
    TFTPredictor.model_type: TFTPredictor,
}

# Horizon tối đa mỗi model đã được huấn luyện / đánh giá.
MODEL_MAX_HORIZON = {"LGBM_14DAY": 14, NBeatsxPredictor.model_type: 14, TFTPredictor.model_type: 14}


def get_predictor(model_type: str):
    try:
        return PREDICTORS[model_type]()
    except KeyError:
        raise ValueError(f"Model '{model_type}' chưa được triển khai.") from None
