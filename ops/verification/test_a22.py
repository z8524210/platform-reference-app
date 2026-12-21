"""无资源反例。运行状态与主库证明仍取真实隔离批次。"""
from unittest import TestCase, main

from a22_cases import CASES, validate, window_check
from wh_cases import Mismatch
from wh_inputs import Refusal


class A22Checks(TestCase):
    def test_protected(self):
        data = dict(employee='qa.leaf', role='qa-field')
        validate('A22-01', data)
        for change in (dict(skip=True), dict(employee='qa.first'), dict(role='system-admin'), dict(registration=2)):
            with self.assertRaises(Refusal):
                validate('A22-01', data | change)

    def test_observer_and_boundaries(self):
        for case, registered in CASES.items():
            facts = dict(registration=registered, business=0, other=0, control=[1, 1],
                         begin=case, end=True, samePending=bool(registered))
            window_check(case, facts)
            for bad in (dict(control=[0, 1]), dict(begin=None), dict(end=False), dict(registration=registered + 1),
                        dict(business=1), dict(other=1), dict(failure={}), dict(samePending=not registered)):
                with self.subTest(case=case, change=bad), self.assertRaises(Mismatch):
                    window_check(case, facts | bad)


if __name__ == '__main__':
    main()
