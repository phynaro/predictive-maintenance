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


def test_metadata_template_field_create_rejects_invalid_type():
    import pytest
    from src.schemas import MetadataTemplateFieldCreate
    with pytest.raises(Exception):
        MetadataTemplateFieldCreate(key="x", label="X", data_type="blob")


def test_metadata_template_field_create_accepts_valid_types():
    from src.schemas import MetadataTemplateFieldCreate
    for dt in ("string", "number", "date", "boolean", "text"):
        f = MetadataTemplateFieldCreate(key="x", label="X", data_type=dt)
        assert f.data_type == dt


def test_build_applied_template_with_values():
    from src.schemas import _build_applied_template_with_values

    class FakeField:
        key = "manufacturer"
        label = "Manufacturer"
        data_type = "string"
        unit = None
        is_mandatory_hint = True
        display_order = 1
        group_label = "Identity"

    class FakeTemplate:
        id = "aaa"
        name = "__global__"
        is_global = True
        is_system = True
        fields = [FakeField()]

    result = _build_applied_template_with_values(FakeTemplate(), {"manufacturer": "ABB"})
    assert result["fields"][0]["value"] == "ABB"
    assert result["fields"][0]["label"] == "Manufacturer"
    assert result["name"] == "__global__"
