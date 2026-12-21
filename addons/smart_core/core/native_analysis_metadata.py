"""Validate the display metadata projected from a native analysis view."""


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def valid_field_metadata(field):
    if not isinstance(field, dict) or not all(_text(field.get(key)) for key in ("name", "label", "fieldType")):
        return False
    if field["fieldType"] != "selection":
        return True
    choices = field.get("selection")
    if not isinstance(choices, (list, tuple)) or not choices:
        return False
    keys = set()
    for choice in choices:
        if not isinstance(choice, (list, tuple)) or len(choice) != 2:
            return False
        key, label = choice
        if not (_text(key) or type(key) is int) or not _text(label) or key in keys:
            return False
        keys.add(key)
    return True


def dimension_label(value, field, boolean_labels):
    if field["fieldType"] == "boolean" and isinstance(value, bool):
        return boolean_labels["boolean_true" if value else "boolean_false"]
    if value is None or value is False or value == "":
        return "—"
    if field["fieldType"] == "boolean":
        raise ValueError("Analysis boolean dimension has an invalid value")
    if field["fieldType"] == "selection":
        for key, label in field["selection"]:
            if type(key) is type(value) and key == value:
                return label
        raise ValueError("Analysis selection value has no native display label")
    if field["fieldType"] == "many2one":
        if (isinstance(value, (list, tuple)) and len(value) == 2
                and type(value[0]) is int and value[0] > 0 and _text(value[1])):
            return value[1]
        raise ValueError("Analysis relation value has no native display name")
    if isinstance(value, (list, tuple, dict)):
        raise ValueError("Analysis dimension value is not a scalar")
    return str(value)
