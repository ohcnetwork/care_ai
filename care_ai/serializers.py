import json

from rest_framework import serializers

from .settings import plugin_settings as settings

max_image_size_bytes = settings.CARE_AI_MAX_IMAGE_SIZE_MB * 1024 * 1024
max_pdf_size_bytes = settings.CARE_AI_MAX_PDFS * 1024 * 1024

allowed_models = (
    settings.CARE_AI_ALLOWED_MODELS.split(",")
    if settings.CARE_AI_ALLOWED_MODELS
    else [settings.CARE_AI_DEFAULT_MODEL]
)


class ContentInputSerializer(serializers.Serializer):
    model = serializers.ChoiceField(
        choices=[(model, model) for model in allowed_models],
        default=settings.CARE_AI_DEFAULT_MODEL,
    )
    text = serializers.CharField(required=False, allow_blank=True)
    prompt = serializers.CharField(required=False, allow_blank=True)
    images = serializers.ListField(
        child=serializers.ImageField(), required=False, allow_empty=True
    )
    pdfs = serializers.ListField(
        child=serializers.FileField(), required=False, allow_empty=True
    )
    # JSON string (multipart): {"type": "json_object"} or {"type": "json_schema", "json_schema": {...}}
    response_format = serializers.CharField(required=False, allow_blank=True, max_length=20000)
    temperature = serializers.FloatField(required=False, min_value=0, max_value=2)

    def validate_response_format(self, value):
        if not value:
            return None
        try:
            parsed = json.loads(value)
        except ValueError:
            raise serializers.ValidationError("Must be a JSON object.")
        if not isinstance(parsed, dict) or parsed.get("type") not in ("json_object", "json_schema"):
            raise serializers.ValidationError("type must be json_object or json_schema.")
        return parsed
    

    def validate_images(self, value):
        errors = []
        if len(value) > settings.CARE_AI_MAX_IMAGES:
            errors.append(
                f"Number of images exceeds the maximum limit of {settings.CARE_AI_MAX_IMAGES}."
            )

        for image in value:
            if image.size > max_image_size_bytes:
                errors.append(f"Image {image.name} exceeds the maximum size of 2MB.")
        if errors:
            raise serializers.ValidationError(errors)
        return value
    
    def validate_pdfs(self, value):
        errors = []
        if len(value) > settings.CARE_AI_MAX_PDFS:
            errors.append(
                f"Number of PDFs exceeds the maximum limit of {settings.CARE_AI_MAX_PDFS}."
            )

        for pdf in value:
            if pdf.size > max_pdf_size_bytes:
                errors.append(f"PDF {pdf.name} exceeds the maximum size of 2MB.")
        if errors:
            raise serializers.ValidationError(errors)
        return value

    def validate(self, attrs):
        if not attrs.get("text") and not attrs.get("images") and not attrs.get("pdfs"):
            raise serializers.ValidationError(
                "At least one of 'text', 'images' or 'pdfs' must be provided."
            )
        return attrs

    class Meta:
        fields = ["text", "images", "pdfs", "model", "prompt", "response_format", "temperature"]
