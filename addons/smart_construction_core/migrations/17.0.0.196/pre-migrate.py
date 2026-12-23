"""Update the retired standard menu label while retaining custom names."""

from pathlib import Path
from xml.etree import ElementTree


def migrate(cr, version):
    if not version:
        return
    view_path = Path(__file__).resolve().parents[2] / "views/support/enterprise_initialization_views.xml"
    declaration = ElementTree.parse(view_path).find(".//menuitem[@id='menu_sc_enterprise_initialization']")
    label = declaration.get("name") if declaration is not None else None
    if not label or label == "企业初始化":
        raise ValueError("Missing current enterprise settings menu label in the native view")
    cr.execute(
        """
        UPDATE ir_ui_menu AS menu
           SET name = (
               SELECT jsonb_object_agg(language, CASE WHEN label = '企业初始化' THEN %s ELSE label END)
                 FROM jsonb_each_text(menu.name) AS names(language, label)
           )
          FROM ir_model_data AS xmlid
         WHERE xmlid.module = 'smart_construction_core'
           AND xmlid.name = 'menu_sc_enterprise_initialization'
           AND xmlid.model = 'ir.ui.menu'
           AND menu.id = xmlid.res_id
           AND EXISTS (
               SELECT 1 FROM jsonb_each_text(menu.name) AS names(language, label)
               WHERE label = '企业初始化'
           )
        """,
        (label,),
    )
