# -*- coding: utf-8 -*-
"""Transfer retained contract identities and normalize the shipped 60-day term."""


TRANSFERRED_XMLIDS = (
    "seed_dict_contract_type_out",
    "seed_dict_contract_type_in",
    "seed_dict_contract_category_build",
)


def migrate(cr, version):
    if not version:
        return
    for name in TRANSFERRED_XMLIDS:
        cr.execute(
            """
            SELECT id
              FROM ir_model_data
             WHERE module = 'smart_construction_seed'
               AND name = %s
               AND model = 'sc.dictionary'
            """,
            (name,),
        )
        seed_rows = cr.fetchall()
        if not seed_rows:
            continue
        if len(seed_rows) != 1:
            raise RuntimeError(
                "INIT-DATA-02 expected one Seed XMLID for %s, found %s"
                % (name, len(seed_rows))
            )
        cr.execute(
            """
            SELECT id
              FROM ir_model_data
             WHERE module = 'smart_construction_core'
               AND name = %s
            """,
            (name,),
        )
        if cr.fetchone():
            raise RuntimeError(
                "INIT-DATA-02 cannot transfer duplicate Core XMLID %s" % name
            )
        cr.execute(
            """
            UPDATE ir_model_data
               SET module = 'smart_construction_core'
             WHERE id = %s
            """,
            (seed_rows[0][0],),
        )
    cr.execute(
        """
        UPDATE account_payment_term term
           SET name = %s,
               write_date = NOW(),
               write_uid = 1
          FROM ir_model_data data
         WHERE data.module = 'smart_construction_core'
           AND data.name = 'account_payment_term_60days'
           AND data.model = 'account.payment.term'
           AND data.res_id = term.id
           AND term.name = '60 Days'
        """,
        ("60 天内全额付款",),
    )
    cr.execute(
        """
        UPDATE account_payment_term term
           SET note = %s,
               write_date = NOW(),
               write_uid = 1
          FROM ir_model_data data
         WHERE data.module = 'smart_construction_core'
           AND data.name = 'account_payment_term_60days'
           AND data.model = 'account.payment.term'
           AND data.res_id = term.id
           AND btrim(regexp_replace(COALESCE(term.note, ''), '<[^>]+>', '', 'g')) = %s
        """,
        ("<p>按单据计算基准日加 60 天，全额到期。</p>", "Payment terms: 60 Days"),
    )
