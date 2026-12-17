"""Retain documented project ownership for existing administration facts."""


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE sc_document_admin_document AS document
           SET company_id = project.company_id
          FROM project_project AS project
         WHERE document.company_id IS NULL
           AND document.project_id = project.id
           AND project.company_id IS NOT NULL
        """
    )
