import unittest
import numpy as np
import pandas as pd
from phase_shift import (
    apply_residual_correction, build_lagged_residual_design, chronological_split,
    estimate_empirical_lag, estimate_physical_lag, fit_residual_couplings,
    haversine_distance_and_bearing, persistence_forecast, regression_metrics,
    seasonal_naive_forecast,
)

class GeometryLagTests(unittest.TestCase):
    def test_same_point_distance(self):
        d,_=haversine_distance_and_bearing(12.9,77.6,12.9,77.6)
        self.assertAlmostEqual(d,0,places=6)
    def test_invalid_latitude(self):
        with self.assertRaises(ValueError): haversine_distance_and_bearing(91,0,0,0)
    def test_wind_from_convention(self):
        # Source west, target east; wind FROM west travels east (270 degrees).
        lag=estimate_physical_lag(12.9,77.5,12.9,77.6,5,270)
        self.assertIsNotNone(lag); self.assertGreater(lag.wind_alignment,.9)
    def test_calm_and_upwind_return_none(self):
        self.assertIsNone(estimate_physical_lag(12.9,77.5,12.9,77.6,.1,270))
        self.assertIsNone(estimate_physical_lag(12.9,77.5,12.9,77.6,5,90))
    def test_empirical_lag(self):
        rng=np.random.default_rng(7); x=rng.normal(size=300)
        y=np.r_[np.zeros(3),x[:-3]]+rng.normal(0,.05,300)
        result=estimate_empirical_lag(x,y,max_lag_hours=6,min_pairs=50)
        self.assertEqual(result.lag_hours,3)
    def test_constant_series_has_no_lag(self):
        self.assertIsNone(estimate_empirical_lag(np.ones(40),np.ones(40)))

class CouplingTests(unittest.TestCase):
    def setUp(self):
        self.data=pd.DataFrame([
            {"timestamp":pd.Timestamp("2026-01-01")+pd.Timedelta(hours=i),
             "station":s,"residual":v}
            for i in range(40) for s,v in (("Target",float(i%7)),("Source",float((i-2)%7)))
        ])
    def test_lagged_design(self):
        X,y=build_lagged_residual_design(self.data,"Target",{"Source":2})
        self.assertEqual(len(X),38); self.assertTrue((X.index==y.index).all())
    def test_duplicates_rejected(self):
        d=pd.concat([self.data,self.data.iloc[[0]]])
        with self.assertRaises(ValueError): build_lagged_residual_design(d,"Target",{"Source":1})
    def test_weights_bounded(self):
        X=pd.DataFrame({"a":np.linspace(-2,2,100),"b":np.linspace(2,-2,100)})
        y=5*X.a-4*X.b
        w=fit_residual_couplings(X,y,alpha=.01,max_total_abs_weight=.4)
        self.assertLessEqual(sum(abs(v) for v in w.values()),.4000001)
    def test_missing_source_is_omitted(self):
        self.assertAlmostEqual(apply_residual_correction(50,{"a":2},{"a":.2,"b":.5}),50.4)

class BaselineValidationTests(unittest.TestCase):
    def test_persistence(self): self.assertEqual(persistence_forecast([1,2,np.nan,4]),4)
    def test_seasonal(self): self.assertEqual(seasonal_naive_forecast(range(30)),6)
    def test_chronological_split(self):
        f=pd.DataFrame({"timestamp":pd.date_range("2026-01-01",periods=100,freq="h")})
        a,b,c=chronological_split(f)
        self.assertLess(a.timestamp.max(),b.timestamp.min())
        self.assertLess(b.timestamp.max(),c.timestamp.min())
        self.assertEqual(len(a)+len(b)+len(c),100)
    def test_metrics(self):
        m=regression_metrics([1,2,3],[1,3,2])
        self.assertEqual(m["n"],3); self.assertAlmostEqual(m["mae"],2/3)

if __name__=="__main__": unittest.main()
