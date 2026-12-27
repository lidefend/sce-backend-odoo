"""Keep business writes within the same native record-rule boundary."""

from functools import wraps


def check_role_scope_after_write(*anchor_fields):
    """A change to an authorization anchor must also pass the destination rule."""
    def decorate(write):
        @wraps(write)
        def checked_write(self, vals):
            if (
                self.env.su or not set(anchor_fields).intersection(vals)
                or not self.env.user._sc_has_enforced_role_scope()
            ):
                return write(self, vals)
            with self.env.cr.savepoint():
                result = write(self, vals)
                self.check_access_rule("write")
                return result
        return checked_write
    return decorate
