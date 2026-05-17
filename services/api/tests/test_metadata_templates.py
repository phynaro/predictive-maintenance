"""Unit tests for metadata template models and schema helpers."""


def test_metadata_template_model_imports():
    from src.models import (
        MetadataTemplate,
        MetadataTemplateField,
        DeviceTypeDefaultTemplate,
        DeviceAppliedTemplate,
    )
    assert MetadataTemplate.__tablename__ == "metadata_templates"
    assert MetadataTemplateField.__tablename__ == "metadata_template_fields"
    assert DeviceTypeDefaultTemplate.__tablename__ == "device_type_default_templates"
    assert DeviceAppliedTemplate.__tablename__ == "device_applied_templates"


def test_device_model_has_custom_metadata():
    from src.models import Device
    col_names = {c.name for c in Device.__table__.columns}
    assert "custom_metadata" in col_names
