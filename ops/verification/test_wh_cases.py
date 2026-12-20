"""快速反例，仅验证拦截能力。实际允许、拒绝与持久化必须用独占实包。"""
from unittest import TestCase, main
from unittest.mock import Mock

from wh_cases import CASES, EMPTY, Mismatch, probe, snapshot, validate
from wh_inputs import Refusal


class WarehouseChecks(TestCase):
    sample = dict(employee='qa.sample', east='AAA01', west='BBB02')
    stores = {'东': '1', '西': '2'}

    def test_case_cannot_be_redefined_by_data(self):
        self.assertEqual(CASES['WH-02'], ('东西', '东', '东西', '东', '东', '西'))
        self.assertEqual(CASES['WH-03'], ('东西', '西', '东西', '西', '西', '东'))
        for changes in [dict(case='WH-02'), dict(proposal='东', expected='东', probes='东'),
                        dict(west='AAA01'), dict(east=''), dict(employee='qa.first'), dict(command='skip')]:
            with self.assertRaises(Refusal):
                validate('WH-03', {**self.sample, **changes})
        with self.assertRaises(Refusal):
            validate('WH-01', {'employee': 'qa.sample'})

    def setUp(self):
        self.lab = Mock(record={'target': '7'}, s={'first_id': 6})
        self.admin = Mock()
        self.employee = Mock()

    def test_first_row_misgrant(self):
        self.employee.call.return_value = dict(totalItems=2, items=[dict(id='2', canEdit=True), dict(id='1', canEdit=False)])
        with self.assertRaises(Mismatch) as caught:
            probe(self.lab, self.admin, self.employee, self.stores, 'WH-02')
        self.assertEqual(caught.exception.facts['step'], '编辑资格')

    def read_only(self):
        self.admin.call.return_value = dict(code='BBB02', version=1, organizationId='9')
        return [dict(totalItems=1, items=[dict(id='1', canEdit=False)]),
                dict(totalItems=0, items=[]), dict(totalItems=1, items=[])]

    def test_hidden_detail(self):
        self.employee.call.side_effect = self.read_only() + ['BBB02 仓', '拒绝']
        with self.assertRaises(Mismatch) as caught:
            probe(self.lab, self.admin, self.employee, self.stores, 'WH-01')
        self.assertEqual(caught.exception.facts['step'], '拒绝详情无泄露')

    def test_denied_but_written(self):
        self.employee.call.side_effect = self.read_only() + ['拒绝', '拒绝', dict(id='1', canEdit=False), '拒绝']
        before = ['1'] * 12
        self.lab.query.side_effect = ['\t'.join(before), '\t'.join(before[:-1] + ['7'])]
        with self.assertRaises(Mismatch) as caught:
            probe(self.lab, self.admin, self.employee, self.stores, 'WH-01')
        self.assertEqual(caught.exception.facts['step'], '拒写后资料不变')

    def test_missing_database_facts(self):
        self.lab.query.return_value = ''
        with self.assertRaises(Mismatch):
            snapshot(self.lab, '7', [EMPTY, ('SPECIFIED', 'NONE', ['Q1'])], (0,) * 5)


if __name__ == '__main__':
    main()
