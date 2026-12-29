"""Bounded transport for the stock Odoo document layout transient form."""
import base64
import binascii
import re
from io import BytesIO

from lxml import etree
from PIL import Image

from odoo import _
from odoo.exceptions import ValidationError
from odoo.tools import file_open, html2plaintext, plaintext2html

# The native wizard exposes internal related fields as well. Never allow clients
# to supply a company, view, action, asset, CSS or report identifier.
_LAYOUTS = (("standard", "标准"), ("boxed", "方框"), ("bold", "加粗"), ("striped", "条纹"))
_LABELS = {
    "layout_background": "背景", "layout_background_image": "自定义背景图片",
    "report_header": "企业标语", "company_details": "企业信息",
}
_TEXT = ("report_header", "company_details", "report_footer")
_IMAGES = ("logo", "layout_background_image")
_COLORS = ("primary_color", "secondary_color")
_EDITABLE = (*_TEXT, *_IMAGES, *_COLORS, "font", "layout_background", "paperformat_id", "report_layout_id")


def _image(value):
    if value is False:
        return False
    if not isinstance(value, str) or len(value) > 2800000:
        raise ValidationError(_("请上传不超过 2 MB 的 PNG 或 JPEG 图片。"))
    try:
        data = base64.b64decode(value, validate=True)
        if len(data) > 2097152:
            raise ValueError()
        with Image.open(BytesIO(data), formats=["PNG", "JPEG"]) as image:
            if image.width * image.height > 8000000:
                raise ValueError()
            image.load()
            out = BytesIO()
            image.save(out, format=image.format)
            return base64.b64encode(out.getvalue())
    except (ValueError, OSError, binascii.Error, Image.DecompressionBombError) as exc:
        raise ValidationError(_("图片无效或过大，请选择 PNG 或 JPEG 图片。")) from exc


def _choices(env, wizard):
    layouts = []
    for key, label in _LAYOUTS:
        row = env.ref("web.report_layout_" + key)
        view = env.ref("web.external_layout_" + key)
        if row.view_id == view and view.active and view.type == "qweb":
            layouts.append((row.id, label))
    current = wizard.company_id.external_report_layout_id
    if not current:
        # web.external_layout uses standard when the company has no layout.
        wizard.report_layout_id = env.ref("web.report_layout_standard")
    elif current != wizard.report_layout_id.view_id or wizard.report_layout_id.id not in dict(layouts):
        # Native onchange can substitute the first report.layout when a custom
        # QWeb view has no matching row. Zero means keep the company's own view.
        layouts.append((0, "保留当前企业布局"))
    papers = env["report.paperformat"].search([("report_ids", "=", False)])
    # A company can already use a paper format also pinned by another report.
    papers |= wizard.company_id.paperformat_id
    return {
        "report_layout_id": layouts,
        "paperformat_id": [(p.id, p.name) for p in papers],
        **{name: wizard._fields[name]._description_selection(env) for name in ("font", "layout_background")},
    }


def _draft(wizard, values, choices):
    if not isinstance(values, dict) or set(values) - set(_EDITABLE):
        raise ValidationError(_("打印样式包含未授权字段。"))
    for name, value in values.items():
        if name in choices:
            if not any(type(value) is type(key) and value == key for key, _label in choices[name]):
                raise ValidationError(_("请选择可用的布局、纸张、字体或背景。"))
        elif name in _IMAGES:
            value = _image(value)
        elif name in _COLORS:
            if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                raise ValidationError(_("请选择有效的颜色。"))
        elif name in _TEXT:
            if not isinstance(value, str) or len(value) > 2000:
                raise ValidationError(_("页眉、企业信息和页脚每项最多 2000 字。"))
            value = plaintext2html(value) if value else ""
        if name == "report_layout_id" and value == 0:
            continue
        wizard[name] = value
    if values.get("report_layout_id") or not wizard.company_id.external_report_layout_id:
        if wizard.report_layout_id.id not in dict(choices["report_layout_id"]):
            raise ValidationError(_("请选择受支持的单据布局。"))
        wizard._onchange_report_layout_id()
    if "logo" in values and not set(_COLORS).intersection(values):
        wizard._onchange_logo()


def _field_values(wizard, choices):
    values = {}
    for name in _EDITABLE:
        value = wizard[name]
        if name in _TEXT:
            value = html2plaintext(value or "", include_references=False).strip()
        elif name in _IMAGES:
            value = value.decode("ascii") if isinstance(value, bytes) else value
        elif wizard._fields[name].type == "many2one":
            value = value.id
        values[name] = value
    if 0 in dict(choices["report_layout_id"]) and (
            wizard.external_report_layout_id == wizard.company_id.external_report_layout_id):
        values["report_layout_id"] = 0
    return values


def _static_data(path, mime):
    with file_open(path, "rb") as source:
        return "data:%s;base64,%s" % (mime, base64.b64encode(source.read()).decode("ascii"))


def _preview(wizard):
    # The sandbox cannot load /web/assets or fetch fonts with the user's session.
    # Bind the stock report bundle directly, never resolve URLs supplied by HTML.
    doc = etree.HTML(str(wizard.preview))
    for link in doc.xpath("//link"):
        link.getparent().remove(link)
    bundle = wizard.env["ir.qweb"]._get_asset_bundle("web.report_assets_common", js=False)
    css = "\n".join(asset.raw.decode("utf-8") for asset in bundle.css() if asset.raw)
    if not css:
        raise ValidationError(_("无法加载单据预览样式。"))
    font = wizard.font or "Lato"
    if font == "Lato":
        src = _static_data("web/static/fonts/lato/Lato-Reg-webfont.woff", "font/woff")
    elif font in ("Roboto", "Open_Sans", "Montserrat", "Oswald", "Raleway", "Tajawal"):
        src = _static_data(f"web/static/fonts/google/{font}/{font}-Regular.ttf", "font/ttf")
    else:
        src = None
    if src:
        css += f"\n@font-face{{font-family:'{font}';src:url({src});font-weight:400}}"
    style = etree.Element("style")
    style.text = css
    doc.find("head").insert(0, style)
    if wizard.layout_background == "Geometric":
        path = "base/static/img/bg_background_template.jpg"
        image = _static_data(path, "image/jpeg")
        for node in doc.xpath("//*[@style]"):
            node.set("style", node.get("style").replace("/" + path, image))
    for node in doc.xpath("//script|//base|//iframe|//object|//embed|//meta[@http-equiv]"):
        node.getparent().remove(node)
    for node in doc.xpath("//*[@href]"):
        del node.attrib["href"]
    return etree.tostring(doc, method="html", encoding="unicode")


def company_document_layout(company, request):
    """Called only after the product has authorized the company and its administrator."""
    if not isinstance(request, dict) or set(request) - {"operation", "values"}:
        raise ValidationError(_("打印样式请求无效。"))
    operation = request.get("operation")
    values = request.get("values", {})
    if operation not in ("open", "preview", "save", "sample") or (operation in ("open", "sample") and values):
        raise ValidationError(_("请先保存打印样式，再下载样张。"))
    scoped = company.with_context({"lang": company.env.lang, "allowed_company_ids": company.ids, "bin_size": False})
    if operation == "sample":
        report = scoped.env.ref("web.action_report_layout_preview")
        pdf, kind = scoped.env["ir.actions.report"]._render_qweb_pdf(report.id, scoped.ids)
        if kind != "pdf" or not pdf.startswith(b"%PDF-"):
            raise ValidationError(_("未生成 PDF 样张。"))
        return {"type": "ir.actions.client", "tag": "document_layout", "params": {
            "pdf": base64.b64encode(pdf).decode("ascii"),
        }}

    # The system-only transient has writable company-related fields. Use new()
    # and native onchange for drafts. Only an explicit save may run their inverse.
    env = scoped.sudo().env
    model = env["base.document.layout"]
    wizard = model.new({"company_id": company.id, **model.default_get(["company_details", "report_footer"])})
    wizard._onchange_company_id()
    choices = _choices(env, wizard)
    _draft(wizard, values, choices)
    if operation == "save":
        if wizard.layout_background == "Custom" and not wizard.layout_background_image:
            raise ValidationError(_("请选择自定义背景图片。"))
        # Preserve native rich text and images that were not edited.
        updates = {name: wizard[name] for name in values if name != "report_layout_id"}
        current = wizard.company_id
        # Native Html distinguishes an unset value (False) from an intentional
        # blank (""). Persist the wizard defaults once, without flattening HTML.
        for name in ("report_footer", "company_details"):
            if name not in values and not isinstance(current[name], str) and wizard[name]:
                updates[name] = wizard[name]
        if values.get("report_layout_id"):
            updates["external_report_layout_id"] = wizard.external_report_layout_id.id
        for name in _COLORS:
            if not current[name] or ("logo" in values and wizard[name] != current[name]):
                updates[name] = wizard[name]
        if "paperformat_id" in updates:
            updates["paperformat_id"] = wizard.paperformat_id.id
        with company.env.cr.savepoint():
            current.write(updates)
        return {"type": "ir.actions.client", "tag": "document_layout", "params": {"saved": True}}

    result = {"preview": _preview(wizard), "values": _field_values(wizard, choices)}
    if operation == "open":
        view = env.ref("web.view_base_document_layout")
        arch = view._get_combined_arch()
        result.update(company=company.display_name, model=model._name, fields=[
            {"name": name, "widget": node.get("widget") or model._fields[name].type,
             "label": _LABELS.get(name) or node.get("string") or model._fields[name]._description_string(env),
             "choices": choices.get(name, []), "required": node.get("required") == "1"}
            for node in arch.iter("field") if (name := node.get("name")) in _EDITABLE
        ])
    return {"type": "ir.actions.client", "tag": "document_layout", "params": result}
