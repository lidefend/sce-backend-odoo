"""Align only existing in-flight contracts with their live OCA reviews."""


def migrate(cr, version):
    if not version:
        return
    cr.execute("""
        UPDATE sc_general_contract AS contract
           SET state = 'under_review'
         WHERE contract.state = 'draft'
           AND contract.validation_status IN ('waiting', 'pending')
           AND EXISTS (
               SELECT 1 FROM tier_review AS step
                WHERE step.model = 'sc.general.contract' AND step.res_id = contract.id
                  AND step.status IN ('waiting', 'pending')
           )
           AND NOT EXISTS (
               SELECT 1 FROM tier_review AS step
                WHERE step.model = 'sc.general.contract' AND step.res_id = contract.id
                  AND step.status = 'rejected'
           )
    """)
