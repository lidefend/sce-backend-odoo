# -*- coding: utf-8 -*-
import threading
import time
import uuid
from unittest.mock import patch

from psycopg2.errors import SerializationFailure

from odoo import SUPERUSER_ID, api
from odoo.exceptions import UserError, ValidationError
from odoo.modules.registry import Registry
from odoo.tests.common import TransactionCase, tagged

from .business_case import BusinessTransactionCase
from .material_stock_fixtures import protected_material_storage, receive_project_material


@tagged("post_install", "-at_install", "sc_gate", "cost_fact_concurrency_v2")
class TestCostFactConcurrencyV2(TransactionCase):
    """Exercise source-header serialization with independent DB transactions."""

    def _environment(self):
        registry = Registry(self.env.cr.dbname)
        cursor = registry.cursor()
        return cursor, api.Environment(cursor, SUPERUSER_ID, {})

    def _fixtures(self, env, *, with_warehouse=False):
        project = env["project.project"].search(
            [("code", "=", "SC-COST-CONCURRENCY-FIXTURE")], limit=1
        )
        if not project:
            project = env["project.project"].create({
                "name": "成本并发隔离测试项目",
                "code": "SC-COST-CONCURRENCY-FIXTURE",
                "company_id": env.company.id,
            })
        cost_code = env["project.cost.code"].search(
            [("code", "=", "SC-CONCURRENCY")], limit=1
        )
        if not cost_code:
            cost_code = env["project.cost.code"].create({
                "name": "成本并发隔离测试科目",
                "code": "SC-CONCURRENCY",
                "type": "other",
            })
        warehouse = env["stock.warehouse"]
        if with_warehouse:
            warehouse = warehouse.search(
                [("company_id", "=", project.company_id.id)], limit=1
            )
            if not warehouse:
                warehouse = warehouse.create({
                    "name": "成本并发隔离测试仓库",
                    "code": "SCCF",
                    "company_id": project.company_id.id,
                })
        return project, cost_code, warehouse

    def _values(self, env, source_id, amount):
        project, cost_code, _warehouse = self._fixtures(env)
        return {
            "project_id": project.id,
            "cost_code_id": cost_code.id,
            "date": "2026-09-02",
            "source_amount": amount,
            "source_currency_id": project.company_id.currency_id.id,
            "source_model": "account.move.line",
            "source_id": source_id,
            "source_line_id": source_id,
            "note": "并发事实序列化测试",
        }

    def _run_transaction(self, operation, errors, started, finished):
        try:
            for attempt in range(2):
                cursor = None
                try:
                    cursor, env = self._environment()
                    started.set()
                    operation(env)
                    cursor.commit()
                    return
                except SerializationFailure:
                    if cursor:
                        cursor.rollback()
                    if attempt:
                        raise
                finally:
                    if cursor:
                        cursor.close()
        except Exception as exc:  # pragma: no cover - surfaced by the parent assertion
            errors.append(exc)
        finally:
            finished.set()

    def test_withdraw_and_replay_share_transaction_order(self):
        source_id = uuid.uuid4().int % 900_000_000 + 100_000_000
        setup_cursor, setup_env = self._environment()
        try:
            values = self._values(setup_env, source_id, 100.0)
            setup_env["project.cost.ledger"]._upsert_generated_cost_rows([values])
            setup_cursor.commit()
        finally:
            setup_cursor.close()

        errors = []
        started = threading.Event()
        finished = threading.Event()
        first_cursor, first_env = self._environment()
        try:
            ledger = first_env["project.cost.ledger"]
            ledger._lock_generated_source_headers([("account.move.line", source_id)])
            thread = threading.Thread(
                target=self._run_transaction,
                args=(
                    lambda env: env["project.cost.ledger"]._upsert_generated_cost_rows(
                        [{**self._values(env, source_id, 200.0), "recognition_state": "active"}]
                    ),
                    errors,
                    started,
                    finished,
                ),
            )
            thread.start()
            self.assertTrue(started.wait(5))
            self.assertFalse(finished.wait(0.2), "replay must wait for the withdrawal lock")
            ledger._withdraw_generated_cost_rows("account.move.line", [source_id])
            first_cursor.commit()
            thread.join(10)
            self.assertFalse(thread.is_alive())
            self.assertFalse(errors)
        finally:
            first_cursor.close()

        verify_cursor, verify_env = self._environment()
        try:
            row = verify_env["project.cost.ledger"].search([
                ("source_model", "=", "account.move.line"),
                ("source_id", "=", source_id),
            ])
            self.assertEqual(row.recognition_state, "active")
            self.assertEqual(row.source_amount, 200.0)
            row.with_context(
                sc_cost_generated_service=row._GENERATED_SERVICE_TOKEN
            ).unlink()
            verify_cursor.commit()
        finally:
            verify_cursor.close()

    def test_receipt_correction_and_supplier_return_use_latest_origin_fact(self):
        setup_cursor, setup_env = self._environment()
        try:
            project, cost_code, warehouse = self._fixtures(
                setup_env, with_warehouse=True
            )
            picking_type = warehouse.in_type_id
            supplier = setup_env["stock.location"].search([("usage", "=", "supplier")], limit=1)
            internal = warehouse.lot_stock_id
            product = setup_env["product.product"].create({
                "name": "并发退货事实材料 " + uuid.uuid4().hex[:8],
                "type": "consu",
                "default_cost_code_id": cost_code.id,
            })
            receipt = setup_env["stock.picking"].create({
                "picking_type_id": picking_type.id,
                "location_id": supplier.id,
                "location_dest_id": internal.id,
            })
            receipt_move = setup_env["stock.move"].create({
                "name": product.name,
                "product_id": product.id,
                "product_uom_qty": 5,
                "quantity": 5,
                "product_uom": product.uom_id.id,
                "picking_id": receipt.id,
                "location_id": supplier.id,
                "location_dest_id": internal.id,
                "project_id": project.id,
                "cost_code_id": cost_code.id,
            })
            return_type = picking_type.return_picking_type_id
            return_picking = setup_env["stock.picking"].create({
                "picking_type_id": return_type.id,
                "location_id": internal.id,
                "location_dest_id": supplier.id,
            })
            return_move = setup_env["stock.move"].create({
                "name": product.name + " supplier return",
                "product_id": product.id,
                "product_uom_qty": 2,
                "quantity": 2,
                "product_uom": product.uom_id.id,
                "picking_id": return_picking.id,
                "location_id": internal.id,
                "location_dest_id": supplier.id,
                "origin_returned_move_id": receipt_move.id,
            })
            origin_values = {
                **self._values(setup_env, receipt_move.id, 100.0),
                "source_model": "stock.move",
                "source_line_id": receipt_move.id,
                "qty": 5,
                "uom_id": product.uom_id.id,
                "cost_code_id": cost_code.id,
                "project_id": project.id,
            }
            setup_env["project.cost.ledger"]._upsert_generated_cost_rows([origin_values])
            setup_cursor.commit()
            ids = (receipt.id, receipt_move.id, return_picking.id, return_move.id, product.id)
        finally:
            setup_cursor.close()

        errors = []
        started = threading.Event()
        finished = threading.Event()
        first_cursor, first_env = self._environment()
        try:
            ledger = first_env["project.cost.ledger"]
            ledger._lock_generated_source_headers([("stock.move", ids[1])])
            ledger._upsert_generated_cost_rows([
                {
                    **self._values(first_env, ids[1], 200.0),
                    "source_model": "stock.move",
                    "source_line_id": ids[1],
                    "qty": 5,
                    "uom_id": first_env["product.product"].browse(ids[4]).uom_id.id,
                }
            ])
            thread = threading.Thread(
                target=self._run_transaction,
                args=(
                    lambda env: env["stock.picking"].browse(ids[2])._create_cost_ledger_from_moves(),
                    errors,
                    started,
                    finished,
                ),
            )
            thread.start()
            self.assertTrue(started.wait(5))
            self.assertFalse(finished.wait(0.2), "supplier return must wait for origin correction")
            first_cursor.commit()
            thread.join(10)
            self.assertFalse(thread.is_alive())
            self.assertFalse(errors)
        finally:
            first_cursor.close()

        verify_cursor, verify_env = self._environment()
        try:
            facts = verify_env["project.cost.ledger"].search([
                ("source_model", "=", "stock.move"),
                ("source_id", "in", [ids[1], ids[3]]),
            ])
            return_fact = facts.filtered(lambda fact: fact.source_id == ids[3])
            self.assertEqual(return_fact.source_amount, -80.0)
            facts.with_context(sc_cost_generated_service=facts._GENERATED_SERVICE_TOKEN).unlink()
            verify_env["stock.move"].browse([ids[3], ids[1]]).unlink()
            verify_env["stock.picking"].browse([ids[2], ids[0]]).unlink()
            verify_env["product.product"].browse(ids[4]).unlink()
            verify_cursor.commit()
        finally:
            verify_cursor.close()

    def test_period_lock_waits_for_fact_boundary_and_rejects_late_write(self):
        setup_source_id = uuid.uuid4().int % 900_000_000 + 100_000_000
        blocked_source_id = uuid.uuid4().int % 900_000_000 + 100_000_000
        setup_cursor, setup_env = self._environment()
        try:
            project = setup_env["project.project"].create({
                "name": "并发期间锁项目 " + uuid.uuid4().hex[:8],
                "company_id": setup_env.company.id,
            })
            _fixture_project, cost_code, _warehouse = self._fixtures(setup_env)
            values = {
                "project_id": project.id,
                "cost_code_id": cost_code.id,
                "date": "2099-12-15",
                "source_amount": 10.0,
                "source_currency_id": project.company_id.currency_id.id,
                "source_model": "account.move.line",
                "source_id": setup_source_id,
                "source_line_id": setup_source_id,
                "note": "并发期间锁测试",
            }
            fact = setup_env["project.cost.ledger"]._upsert_generated_cost_rows([values])
            period_id = fact.period_id.id
            project_id = project.id
            setup_cursor.commit()
        finally:
            setup_cursor.close()

        errors = []
        blocked = []
        started = threading.Event()
        finished = threading.Event()
        first_cursor, first_env = self._environment()
        try:
            period = first_env["project.cost.period"].browse(period_id)
            period.action_lock_period(reason="并发期间锁测试")

            def attempt_late_fact(env):
                try:
                    env["project.cost.ledger"]._upsert_generated_cost_rows([{
                        **values,
                        "source_amount": 20.0,
                        "source_id": blocked_source_id,
                        "source_line_id": blocked_source_id,
                        "date": "2099-12-15",
                    }])
                except UserError:
                    blocked.append(True)

            thread = threading.Thread(
                target=self._run_transaction,
                args=(attempt_late_fact, errors, started, finished),
            )
            thread.start()
            self.assertTrue(started.wait(5))
            self.assertFalse(finished.wait(0.2), "fact write must wait for the period row")
            first_cursor.commit()
            thread.join(10)
            self.assertFalse(thread.is_alive())
            self.assertFalse(errors)
            self.assertEqual(blocked, [True])
        finally:
            first_cursor.close()

        cleanup_cursor, cleanup_env = self._environment()
        try:
            period = cleanup_env["project.cost.period"].browse(period_id)
            period.write({
                "locked": False,
                "locked_by": False,
                "locked_at": False,
                "lock_reason": False,
            })
            facts = cleanup_env["project.cost.ledger"].search([
                ("source_model", "=", "account.move.line"),
                ("source_id", "in", [setup_source_id, blocked_source_id]),
            ])
            self.assertEqual(facts.mapped("source_id"), [setup_source_id])
            facts.with_context(sc_cost_generated_service=facts._GENERATED_SERVICE_TOKEN).unlink()
            cleanup_env["sc.audit.log"].search([
                ("model", "=", "project.cost.period"), ("res_id", "=", period_id)
            ]).unlink()
            period.unlink()
            cleanup_env["project.project"].browse(project_id).unlink()
            cleanup_cursor.commit()
        finally:
            cleanup_cursor.close()

    def test_concurrent_project_returns_conserve_original_issue_quantity(self):
        setup_cursor, setup_env = self._environment()
        try:
            project, _cost_code, warehouse = self._fixtures(
                setup_env, with_warehouse=True
            )
            product = setup_env["product.product"].create({
                "name": "并发项目退库材料 " + uuid.uuid4().hex[:8],
                "type": "product",
                "standard_price": 12,
                "purchase_line_warn": "no-message",
            })

            location = protected_material_storage(setup_env, warehouse)

            def outbound(name, outbound_type, qty, origin_line_id=False):
                return setup_env["sc.material.outbound"].create({
                    "name": name,
                    "outbound_type": outbound_type,
                    "project_id": project.id,
                    "warehouse_id": warehouse.id,
                    "source_location_id": location.id,
                    "currency_id": project.company_id.currency_id.id,
                    "line_ids": [(0, 0, {
                        "product_id": product.id,
                        "product_uom_id": product.uom_id.id,
                        "qty": qty,
                        "origin_issue_line_id": origin_line_id,
                    })],
                })

            receive_project_material(setup_env, project, warehouse, product, 5, location=location)
            issue = outbound("并发原领用", "issue", 5)
            issue.action_submit()
            issue.action_issue()
            first_return = outbound("并发退库一", "return", 3, issue.line_ids.id)
            second_return = outbound("并发退库二", "return", 3, issue.line_ids.id)
            first_return.action_submit()
            second_return.action_submit()
            ids = (issue.id, issue.line_ids.id, first_return.id, second_return.id, product.id)
            setup_cursor.commit()
        finally:
            setup_cursor.close()

        errors = []
        blocked = []
        started = threading.Event()
        finished = threading.Event()
        first_cursor, first_env = self._environment()
        try:
            first_env["sc.material.outbound"].browse(ids[2]).action_issue()

            def attempt_second_return(env):
                try:
                    env["sc.material.outbound"].browse(ids[3]).action_issue()
                except ValidationError:
                    blocked.append(True)

            thread = threading.Thread(
                target=self._run_transaction,
                args=(attempt_second_return, errors, started, finished),
            )
            thread.start()
            self.assertTrue(started.wait(5))
            self.assertFalse(finished.wait(0.2), "second return must wait for the origin issue row")
            first_cursor.commit()
            thread.join(10)
            self.assertFalse(thread.is_alive())
            self.assertFalse(errors)
            self.assertEqual(blocked, [True])
        finally:
            first_cursor.close()

        cleanup_cursor, cleanup_env = self._environment()
        try:
            origin = cleanup_env["sc.material.outbound.line"].browse(ids[1])
            self.assertEqual(origin.returned_qty, 3)
            returns = cleanup_env["sc.material.outbound"].browse([ids[2], ids[3]])
            self.assertEqual(returns.mapped("state"), ["issued", "approved"])
            facts = cleanup_env["project.cost.ledger"].search([
                ("source_model", "=", "sc.material.outbound"),
                ("source_id", "in", [ids[0], ids[2], ids[3]]),
            ])
            self.assertEqual(set(facts.mapped("source_id")), {ids[0], ids[2]})
            self.assertEqual(returns[0].stock_picking_id.state, "done")
            self.assertFalse(returns[1].stock_picking_id)
            # Committed native stock facts are immutable. These unique fixtures belong
            # to the disposable managed test database and expire with that database.
        finally:
            cleanup_cursor.close()

    def _material_storage_race_fixture(self, cursor, *, protected):
        env = api.Environment(cursor, SUPERUSER_ID, {})
        marker = uuid.uuid4().hex[:10]
        company = env["res.company"].create({"name": "材料库存并发验收 " + marker})
        BusinessTransactionCase.register_business_company(company)
        context = {"allowed_company_ids": company.ids}
        env = api.Environment(cursor, SUPERUSER_ID, context)
        project = env["project.project"].create({"name": "材料验收项目 " + marker, "company_id": company.id})
        warehouse = env["stock.warehouse"].search([("company_id", "=", company.id)], limit=1)
        location = protected_material_storage(env, warehouse) if protected else warehouse.lot_stock_id
        actors = env["res.users"].with_context(no_reset_password=True).create([
            {
                "name": "材料验收 " + suffix + marker, "login": suffix + "_stock_race_" + marker,
                "email": "material-race@example.invalid", "company_id": company.id,
                "company_ids": [(6, 0, company.ids)], "groups_id": [(6, 0, env.ref(group).ids)],
            }
            for suffix, group in (
                ("industry", "smart_construction_core.group_sc_role_material_manager"),
                ("native", "stock.group_stock_manager"),
            )
        ])
        category = env["product.category"].create({
            "name": "材料估值 " + marker, "property_cost_method": "standard",
            "property_valuation": "manual_periodic",
        })
        product = env["product.product"].create({
            "name": "材料并发样品 " + marker, "type": "product", "company_id": company.id,
            "categ_id": category.id, "standard_price": 12,
        })
        receive_project_material(
            env, project, warehouse, product, 60, location=location, warehouse_user=actors[0],
        )
        supplier = env.ref("stock.stock_location_suppliers")
        native_receipt = env["stock.picking"].with_user(actors[1]).create({
            "company_id": company.id, "picking_type_id": warehouse.in_type_id.id,
            "location_id": supplier.id, "location_dest_id": location.id,
            "move_ids": [(0, 0, {"name": product.name, "product_id": product.id,
                                "product_uom": product.uom_id.id, "product_uom_qty": 1,
                                "location_id": supplier.id, "location_dest_id": location.id})],
        })
        native_receipt.action_confirm()
        native_receipt.move_ids.quantity = 1
        native_receipt.move_ids.picked = True
        return env, context, actors, project, warehouse, location, product, native_receipt

    def test_protected_storage_orders_real_native_receipt_and_material_issue(self):
        registry = Registry(self.env.cr.dbname)
        for first in ("native", "industry"):
            with self.subTest(first=first):
                with registry.cursor() as cursor:
                    env, context, actors, project, warehouse, location, product, native = (
                        self._material_storage_race_fixture(cursor, protected=True)
                    )
                    issue = env["sc.material.outbound"].with_user(actors[0]).create({
                        "project_id": project.id, "warehouse_id": warehouse.id, "source_location_id": location.id,
                        "line_ids": [(0, 0, {"product_id": product.id, "product_uom_id": product.uom_id.id, "qty": 30})],
                    })
                    issue.action_submit()
                    authorized = {
                        "native": (actors[1].id, "stock.picking", native.id, "button_validate"),
                        "industry": (actors[0].id, "sc.material.outbound", issue.id, "action_issue"),
                    }
                    line_class = type(env["stock.move.line"])
                    cursor.commit()

                pause, resume = threading.Event(), threading.Event()
                other_ready = threading.Event()
                pids, results = {}, {}
                actual_check = line_class._sc_check_protected_material_movement

                def arrange_order(line, actual_location, bucket, quantity):
                    if line.env.uid == authorized[first][0] and actual_location.id == location.id and not pause.is_set():
                        pause.set()
                        if not resume.wait(12):
                            raise RuntimeError("stock race observer timed out")
                    return actual_check(line, actual_location, bucket, quantity)

                def execute(actor):
                    uid, model, record, action = authorized[actor]
                    try:
                        for attempt in range(2):
                            with registry.cursor() as cursor:
                                user_env = api.Environment(cursor, uid, context)
                                self.assertFalse(user_env.su)
                                cursor.execute("SET LOCAL lock_timeout = '8s'")
                                cursor.execute("SELECT pg_backend_pid()")
                                pids[actor] = cursor.fetchone()[0]
                                if actor != first:
                                    other_ready.set()
                                try:
                                    getattr(user_env[model].browse(record), action)()
                                    cursor.commit()
                                    results[actor] = ("committed", attempt)
                                    return
                                except SerializationFailure:
                                    cursor.rollback()
                                    if attempt:
                                        raise
                                except ValidationError as error:
                                    cursor.rollback()
                                    results[actor] = (str(error), attempt)
                                    return
                    except Exception as error:
                        results[actor] = (repr(error), -1)

                other = "industry" if first == "native" else "native"
                one = threading.Thread(target=execute, args=(first,))
                two = threading.Thread(target=execute, args=(other,))
                with patch.object(line_class, "_sc_check_protected_material_movement", arrange_order):
                    one.start()
                    try:
                        self.assertTrue(pause.wait(5), results)
                        two.start()
                        self.assertTrue(other_ready.wait(5), results)
                        deadline = time.monotonic() + 4
                        while True:
                            with registry.cursor() as cursor:
                                cursor.execute("SELECT pg_blocking_pids(%s)", [pids[other]])
                                blockers = cursor.fetchone()[0]
                            if pids[first] in blockers:
                                break
                            self.assertLess(time.monotonic(), deadline, results)
                            time.sleep(0.05)
                    finally:
                        resume.set()
                        one.join(10)
                        if two.ident:
                            two.join(10)
                self.assertFalse(one.is_alive() or two.is_alive(), results)
                self.assertEqual(results.get("industry"), ("committed", 0), results)
                self.assertIn("缺少同项目实物来源", results.get("native", ("", -1))[0], results)
                if first == "industry":
                    self.assertEqual(results["native"][1], 1, results)
                with registry.cursor() as cursor:
                    env = api.Environment(cursor, SUPERUSER_ID, context)
                    confirmed = env["sc.material.outbound"].browse(issue.id)
                    raw = env["stock.picking"].browse(native.id)
                    quants = env["stock.quant"].search([
                        ("product_id", "=", product.id), ("location_id", "=", location.id),
                    ])
                    self.assertNotEqual(raw.state, "done")
                    self.assertFalse(raw.move_ids.stock_valuation_layer_ids)
                    self.assertEqual((sum(quants.mapped("quantity")), sum(quants.mapped("reserved_quantity"))), (30, 0))
                    self.assertEqual(confirmed.stock_picking_id.state, "done")
                    self.assertEqual(sum(confirmed.stock_picking_id.move_ids.stock_valuation_layer_ids.mapped("value")), -360)
                    self.assertEqual(confirmed.line_ids.consumption_cost_id.source_amount, 360)

    def test_material_storage_activation_drains_native_ordinary_snapshot(self):
        registry = Registry(self.env.cr.dbname)
        with registry.cursor() as cursor:
            env, context, actors, _project, _warehouse, location, product, native = (
                self._material_storage_race_fixture(cursor, protected=False)
            )
            manager, native_user = actors.ids
            cursor.commit()

        with registry.cursor() as stale:
            native_env = api.Environment(stale, native_user, context)
            self.assertFalse(native_env.su)
            self.assertEqual(native_env["stock.location"].browse(location.id).sc_material_storage_state, "ordinary")
            with registry.cursor() as prepare:
                storage = api.Environment(prepare, manager, context)["stock.location"].browse(location.id)
                storage.action_sc_prepare_material_storage()
                prepare.commit()
            with registry.cursor() as activate:
                storage = api.Environment(activate, manager, context)["stock.location"].browse(location.id)
                with self.assertRaisesRegex(ValidationError, "较早、未可核对或预备中的数据库事务"):
                    storage.action_sc_activate_material_storage()
                activate.rollback()
            native_env["stock.picking"].browse(native.id).button_validate()
            stale.commit()

        with registry.cursor() as cursor:
            env = api.Environment(cursor, manager, context)
            storage = env["stock.location"].browse(location.id)
            with self.assertRaisesRegex(ValidationError, "存量无法对账"):
                storage.action_sc_activate_material_storage()
            cursor.rollback()
        with registry.cursor() as cursor:
            env = api.Environment(cursor, manager, context)
            storage = env["stock.location"].browse(location.id)
            self.assertEqual(storage.sc_material_storage_state, "pending")
            self.assertEqual(env["stock.picking"].browse(native.id).state, "done")
            self.assertEqual(sum(env["stock.quant"].search([
                ("location_id", "=", location.id), ("product_id", "=", product.id),
            ]).mapped("quantity")), 61)

        with registry.cursor() as cursor:
            env, context, actors, _project, warehouse, location, product, _native = (
                self._material_storage_race_fixture(cursor, protected=False)
            )
            manager, native_user = actors.ids
            outbound_type = warehouse.out_type_id
            outbound_type.reservation_method = "manual"
            destination = env.ref("stock.stock_location_customers")

            def make_outbound():
                picking = env["stock.picking"].with_user(native_user).create({
                    "company_id": location.company_id.id, "picking_type_id": outbound_type.id,
                    "location_id": location.id, "location_dest_id": destination.id,
                    "move_ids": [(0, 0, {
                        "name": product.name, "product_id": product.id, "product_uom": product.uom_id.id,
                        "product_uom_qty": 1, "location_id": location.id, "location_dest_id": destination.id,
                    })],
                })
                picking.action_confirm()
                return picking

            reserved, waiting = make_outbound(), make_outbound()
            reserved.action_assign()
            self.assertEqual(reserved.state, "assigned")
            cursor.commit()

        with registry.cursor() as cursor:
            storage = api.Environment(cursor, manager, context)["stock.location"].browse(location.id)
            storage.action_sc_prepare_material_storage()
            cursor.commit()

        with registry.cursor() as cursor:
            storage = api.Environment(cursor, manager, context)["stock.location"].browse(location.id)
            with self.assertRaisesRegex(ValidationError, "还有原生预留"):
                storage.action_sc_activate_material_storage()
            cursor.rollback()

        with registry.cursor() as cursor:
            native_env = api.Environment(cursor, native_user, context)
            self.assertFalse(native_env.su)
            with self.assertRaisesRegex(ValidationError, "暂不可新增预留"), cursor.savepoint():
                native_env["stock.picking"].browse(waiting.id).action_assign()
            native_env["stock.picking"].browse(reserved.id).action_cancel()
            cursor.commit()

        with registry.cursor() as cursor:
            env = api.Environment(cursor, manager, context)
            storage = env["stock.location"].browse(location.id)
            storage.action_sc_activate_material_storage()
            current_stock = env["stock.quant"].search([
                ("location_id", "=", location.id), ("product_id", "=", product.id),
            ])
            self.assertEqual(storage.sc_material_storage_state, "protected")
            self.assertEqual((sum(current_stock.mapped("quantity")), sum(current_stock.mapped("reserved_quantity"))), (60, 0))
