import unittest

from request_admission import RequestAdmission


class RequestAdmissionTests(unittest.IsolatedAsyncioTestCase):
    async def test_capacity_is_bounded_and_full_requests_are_rejected(self):
        admission = RequestAdmission(2)
        self.assertTrue(await admission.try_acquire())
        self.assertTrue(await admission.try_acquire())
        self.assertFalse(await admission.try_acquire())
        admission.release()
        self.assertTrue(await admission.try_acquire())
        self.assertFalse(await admission.try_acquire())
        admission.release()
        admission.release()

    async def test_concurrent_admission_never_exceeds_capacity(self):
        import asyncio

        admission = RequestAdmission(3)
        results = await asyncio.gather(
            *(admission.try_acquire() for _ in range(25))
        )
        admitted = sum(results)
        self.assertEqual(admitted, 3)
        for _ in range(admitted):
            admission.release()

    async def test_rejected_requests_do_not_consume_capacity(self):
        admission = RequestAdmission(1)
        self.assertTrue(await admission.try_acquire())
        self.assertFalse(await admission.try_acquire())
        admission.release()
        self.assertTrue(await admission.try_acquire())
        admission.release()

    async def test_over_release_is_rejected(self):
        admission = RequestAdmission(1)
        self.assertTrue(await admission.try_acquire())
        admission.release()
        with self.assertRaises(ValueError):
            admission.release()

    def test_invalid_capacity_is_rejected(self):
        for capacity in (0, -1, 1.5, True, "2"):
            with self.subTest(capacity=capacity):
                with self.assertRaises(ValueError):
                    RequestAdmission(capacity)


if __name__ == "__main__":
    unittest.main()
