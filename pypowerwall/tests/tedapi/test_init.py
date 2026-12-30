import json
import logging
import time
from unittest.mock import patch, MagicMock
import math

from pypowerwall.tedapi import TEDAPI
from pypowerwall.tedapi.pypowerwall_tedapi import ElectricalWiringVoltages, ElectricalWiring
import pytest

@pytest.fixture
def mock_tedapi():
    """Create a TEDAPI instance with mocked connection"""
    with patch('pypowerwall.tedapi.TEDAPI.connect', return_value="TEST_DIN"):
        api = TEDAPI("test_password", pwcacheexpire=50)
        api.pwcache = {
            "status": {
                "control": {
                    "meterAggregates": [
                        {"location": "LOAD", "realPowerW": 1500},
                        {"location": "SOLAR", "realPowerW": 3000},
                        {"location": "BATTERY", "realPowerW": -500}
                    ]
                }
            }
        }
    return api

class TestTEDAPIPowerMethods:
    def test_current_power_single_location(self, mock_tedapi):
        """Test current power for single location"""
        mock_tedapi.pwcachetime = {"status": time.time()}

        assert mock_tedapi.current_power("LOAD") == 1500
        assert mock_tedapi.current_power("SOLAR") == 3000
        assert mock_tedapi.current_power("BATTERY") == -500

    def test_current_power_all_locations(self, mock_tedapi):
        """Test current power for all locations"""
        mock_tedapi.pwcachetime = {"status": time.time()}

        result = mock_tedapi.current_power()
        assert result == {"LOAD": 1500, "SOLAR": 3000, "BATTERY": -500}

class TestElectricalWiringVoltages:
    """Tests the ElectricalWiringVoltages class for handling None values and voltage calculations"""
    
    def test_all_none_values(self):
        """Test grid down scenario where all voltages are None"""
        wiring = ElectricalWiringVoltages(None, None, None)
        assert wiring.electrical_wiring == ElectricalWiring.LOW_VOLTAGE, "All None values should return a low voltage"
        assert wiring.line_to_line_voltage == 0, "All None values should return 0"
    
    def test_all_zero_values(self):
        """Test scenario where all voltages are zero"""
        wiring = ElectricalWiringVoltages(None, None, None)
        assert wiring.electrical_wiring == ElectricalWiring.LOW_VOLTAGE, "All zero values should return a low voltage"
        assert wiring.line_to_line_voltage == 0, "All zero values should return 0"
    
    def test_mixed_none_and_zero_values(self):
        """Test mixed None and zero values"""
        wiring = ElectricalWiringVoltages(None, 0, None)
        assert wiring.electrical_wiring == ElectricalWiring.LOW_VOLTAGE, "Mixed None and zero should return a low voltage"
        assert wiring.line_to_line_voltage == 0, "Mixed None and zero should return 0"
    
    def test_single_phase_one_voltage(self):
        """Test single-phase system with one active voltage (UK style)"""
        wiring = ElectricalWiringVoltages(230, None, None)
        assert wiring.electrical_wiring == ElectricalWiring.SINGLE_PHASE, "Single voltage should be returned as single phase"
        assert wiring.line_to_line_voltage == 230, "Single voltage should be returned as-is"
        
        wiring = ElectricalWiringVoltages(None, 240, None)
        assert wiring.electrical_wiring == ElectricalWiring.SINGLE_PHASE, "Single voltage should be returned as single phase"
        assert wiring.line_to_line_voltage == 240, "Single voltage should be returned as-is"
        
        wiring = ElectricalWiringVoltages(None, None, 250)
        assert wiring.electrical_wiring == ElectricalWiring.SINGLE_PHASE, "Single voltage should be returned as single phase"
        assert wiring.line_to_line_voltage == 250, "Single voltage should be returned as-is"
    
    def test_single_phase_with_residual_voltage(self):
        """Test single-phase with residual voltage on inactive legs (below threshold)"""
        wiring = ElectricalWiringVoltages(120, 50, None)
        # Only 120V is significant (>100V threshold), so it should return 120
        assert wiring.electrical_wiring == ElectricalWiring.SINGLE_PHASE, "Single voltage + residual should be returned as single phase"
        assert wiring.line_to_line_voltage == 120, "Single voltage + residual should be returned as-is"
        
        wiring = ElectricalWiringVoltages(120, None, 80)
        # Only 120V is significant (>100V threshold), so it should return 120
        assert wiring.electrical_wiring == ElectricalWiring.SINGLE_PHASE, "Single voltage + residual should be returned as single phase"
        assert wiring.line_to_line_voltage == 120, "Single voltage + residual should be returned as-is"
    
    def test_split_phase_two_voltages(self):
        """Test split-phase system (North American 240V)"""
        wiring = ElectricalWiringVoltages(120, 120, None)
        assert wiring.electrical_wiring == ElectricalWiring.SPLIT_PHASE, "Split phase should return split phase."
        assert wiring.line_to_line_voltage == 240, "Split-phase should sum two voltages"
        
        wiring = ElectricalWiringVoltages(110, 115, None)
        assert wiring.electrical_wiring == ElectricalWiring.SPLIT_PHASE, "Split phase should return split phase."
        assert wiring.line_to_line_voltage == 225, "Split-phase should sum two voltages"
    
    def test_three_phase_voltages(self):
        """Test three-phase system calculations"""
        # Standard three-phase 208V system (120V phase-to-neutral)
        v1n = v2n = v3n = 120
        wiring = ElectricalWiringVoltages(v1n, v2n, v3n)
        assert wiring.electrical_wiring == ElectricalWiring.THREE_PHASE, "Three phase should return three phase."
        # For three-phase, line-to-line voltage = sqrt(3) * phase voltage
        # With 120V phase-to-neutral, we expect approximately 208V line-to-line
        result = wiring.line_to_line_voltage
        expected = math.sqrt(v1n**2 + v2n**2 + v1n * v2n)
        assert abs(result - expected) < 0.1, f"Three-phase calculation incorrect: {result} vs {expected}"
        assert abs(result - 207.85) < 0.1, "Three-phase 120V should yield ~208V line-to-line"
    
    def test_three_phase_with_none_values(self):
        """Test three-phase calculation when None values are passed (regression test for bug)"""
        # This should not raise TypeError anymore
        wiring = ElectricalWiringVoltages(None, 120, 120)
        assert wiring.electrical_wiring == ElectricalWiring.SPLIT_PHASE, "Three phase with a None should be recognised as split phase."
        # With one None converted to 0, we have effectively two voltages
        # sqrt(0^2 + 120^2 + 0*120) + sqrt(120^2 + 120^2 + 120*120) + sqrt(120^2 + 0^2 + 120*0)
        # = sqrt(14400) + sqrt(43200) + sqrt(14400) = 120 + 207.85 + 120 = 447.85 / 3 = 149.28
        result = wiring.line_to_line_voltage
        assert isinstance(result, (int, float)), "Should return numeric value, not raise TypeError"
        assert result > 0, "Should calculate a positive voltage"
    
    def test_three_phase_european_400v(self):
        """Test three-phase European 400V system (230V phase-to-neutral)"""
        v1n = v2n = v3n = 230
        wiring = ElectricalWiringVoltages(v1n, v2n, v3n)
        assert wiring.electrical_wiring == ElectricalWiring.THREE_PHASE, "Three phase should return three phase."
        result = wiring.line_to_line_voltage
        
        # European system: 230V phase-to-neutral, ~400V line-to-line
        expected = math.sqrt(v1n**2 + v2n**2 + v1n * v2n)
        assert abs(result - expected) < 0.1, "Three-phase 230V should yield ~400V"
        assert abs(result - 398.37) < 0.1, "European three-phase should be ~400V"
    
    def test_preserves_existing_numeric_behavior(self):
        """Test that existing numeric behavior is preserved"""
        # Single phase
        wiring = ElectricalWiringVoltages(240, 0, 0)
        assert wiring.line_to_line_voltage == 240
        
        # Split phase
        wiring = ElectricalWiringVoltages(120, 120, 0)
        assert wiring.line_to_line_voltage == 240
        
        # Three phase - verify calculation formula
        v1 = 120
        v2 = 120
        v3 = 120
        wiring = ElectricalWiringVoltages(v1, v2, v3)
        result = wiring.line_to_line_voltage
        v12 = math.sqrt(v1**2 + v2**2 + v1 * v2)
        v23 = math.sqrt(v2**2 + v3**2 + v2 * v3)
        v31 = math.sqrt(v3**2 + v1**2 + v3 * v1)
        expected = (v12 + v23 + v31) / 3
        assert abs(result - expected) < 0.001, "Existing three-phase formula should be preserved"
    
    def test_low_voltage_scenario(self):
        """Test low voltage scenario (all below threshold)"""
        # All below 100V threshold, should return sum
        wiring = ElectricalWiringVoltages(50, 60, 40)
        assert wiring.electrical_wiring == ElectricalWiring.LOW_VOLTAGE, "Low voltage should have low voltage reported."
        assert wiring.line_to_line_voltage == 150, "Low voltages should be summed"
    
    def test_mixed_none_and_valid_values(self):
        """Test various combinations of None and valid values"""
        # One valid, two None
        assert ElectricalWiringVoltages(240, None, None).line_to_line_voltage == 240
        assert ElectricalWiringVoltages(None, 240, None).line_to_line_voltage == 240
        assert ElectricalWiringVoltages(None, None, 240).line_to_line_voltage == 240
        
        # Two valid, one None - should trigger split-phase logic
        assert ElectricalWiringVoltages(120, 120, None).line_to_line_voltage == 240
        assert ElectricalWiringVoltages(120, None, 120).line_to_line_voltage == 240
        assert ElectricalWiringVoltages(None, 120, 120).line_to_line_voltage == 240

    def test_single_phase_power(self):
        """Test combining power for a single phase."""
        wiring = ElectricalWiringVoltages(240, 20, 32)
        assert wiring.combine_power(100, 2, 4) == 100, "Single phase power should only use valid phases."

        wiring = ElectricalWiringVoltages(20, 200, 32)
        assert wiring.combine_power(None, 2000, 4) == 2000, "Single phase power should only use valid phases (None present)."

        wiring = ElectricalWiringVoltages(20, 200, 32)
        assert wiring.combine_power(None, 2, 400) == 2, "Should not sum power of phases that are invalid."

        wiring = ElectricalWiringVoltages(20, 200, 32)
        assert wiring.combine_power(None, 200, 400) == 200, "Should not sum power of phases that are invalid."

    def test_split_phase_power(self):
        """Tests combining power for split phases."""
        wiring = ElectricalWiringVoltages(240, 240, 32)
        assert wiring.combine_power(100, 2, 4) == 102, "Split phase power should only use valid phases."

        wiring = ElectricalWiringVoltages(20, 200, 320)
        assert wiring.combine_power(None, 2000, 400) == 2400, "Split phase power should only use valid phases (None present)."

        wiring = ElectricalWiringVoltages(200, 200, 32)
        assert wiring.combine_power(None, 2, 400) == 2, "Should not sum power of phases that are invalid."

        wiring = ElectricalWiringVoltages(200, 200, 32)
        assert wiring.combine_power(123, 200, 400) == 323, "Should not sum power of phases that are invalid."

    def test_three_phase_power(self):
        """Tests combining power for three phases."""
        wiring = ElectricalWiringVoltages(240, 240, 240)
        assert wiring.combine_power(100, 2, 4) == 106, "Three phase power should sum all power."

        wiring = ElectricalWiringVoltages(240, 240, 240)
        assert wiring.combine_power(1000, 1000, 1000) == 3000, "Three phase power should sum all power."

    def test_low_voltage_power(self):
        """Tests combining power for three phases."""
        wiring = ElectricalWiringVoltages(24, 24, 24)
        assert wiring.combine_power(100, 2, 4) == None, "Insufficient voltage should report no power."

        wiring = ElectricalWiringVoltages(None, None, None)
        assert wiring.combine_power(None, None, None) == None, "None on the input voltages should report no power."

# --- v1r follower skip tests ---

LEADER_DIN = "1707000-11-J--TG12000000001Z"
FOLLOWER1_DIN = "1707000-11-J--TG12000000002Z"
FOLLOWER2_DIN = "1707000-11-J--TG12000000003Z"
EXPANSION_DIN = "2707000-11-J--TG12000000004Z"

# Minimal ComponentsQuery response payload — enough for get_pw3_vitals() to parse
LEADER_PAYLOAD = json.dumps({
    "components": {
        "pws": [{"signals": [], "activeAlerts": []}],
        "pch": [{"signals": [
            {"name": "PCH_PvState_A", "value": 0, "textValue": "Pv_Active", "boolValue": False, "timestamp": 0},
            {"name": "PCH_PvVoltageA", "value": 300, "textValue": "", "boolValue": False, "timestamp": 0},
            {"name": "PCH_PvCurrentA", "value": 5, "textValue": "", "boolValue": False, "timestamp": 0},
            {"name": "PCH_AcFrequency", "value": 60.0, "textValue": "", "boolValue": False, "timestamp": 0},
            {"name": "PCH_AcVoltageAN", "value": 120, "textValue": "", "boolValue": False, "timestamp": 0},
            {"name": "PCH_AcVoltageBN", "value": 120, "textValue": "", "boolValue": False, "timestamp": 0},
            {"name": "PCH_AcVoltageAB", "value": 240, "textValue": "", "boolValue": False, "timestamp": 0},
            {"name": "PCH_BatteryPower", "value": 1000, "textValue": "", "boolValue": False, "timestamp": 0},
            {"name": "PCH_AcMode", "value": 0, "textValue": "AC_Connected", "boolValue": False, "timestamp": 0},
        ], "activeAlerts": []}],
        "bms": [
            {"signals": [
                {"name": "BMS_nominalEnergyRemaining", "value": 10.0, "textValue": "", "boolValue": False, "timestamp": 0},
                {"name": "BMS_nominalFullPackEnergy", "value": 13.5, "textValue": "", "boolValue": False, "timestamp": 0},
            ], "activeAlerts": []},
            {"signals": [
                {"name": "BMS_nominalEnergyRemaining", "value": 9.0, "textValue": "", "boolValue": False, "timestamp": 0},
                {"name": "BMS_nominalFullPackEnergy", "value": 13.5, "textValue": "", "boolValue": False, "timestamp": 0},
            ], "activeAlerts": []},
        ],
        "hvp": [
            {"partNumber": "1707000-11-J", "serialNumber": "TG12000000001Z", "signals": [], "activeAlerts": []},
            {"partNumber": "2707000-11-J", "serialNumber": "TG12000000004Z", "signals": [], "activeAlerts": []},
        ],
        "baggr": [{"signals": [], "activeAlerts": []}],
    }
})

NONE_SOLAR_PAYLOAD = json.dumps({
    "components": {
        "pws": [{"signals": [], "activeAlerts": []}],
        "pch": [{"signals": [
            {"name": "PCH_PvState_A", "value": 0, "textValue": "Pv_Standby", "boolValue": False, "timestamp": 0},
            {"name": "PCH_PvVoltageA", "value": None, "textValue": "", "boolValue": False, "timestamp": 0},
            {"name": "PCH_PvCurrentA", "value": None, "textValue": "", "boolValue": False, "timestamp": 0},
            {"name": "PCH_AcFrequency", "value": 60.0, "textValue": "", "boolValue": False, "timestamp": 0},
            {"name": "PCH_AcVoltageAN", "value": 120, "textValue": "", "boolValue": False, "timestamp": 0},
            {"name": "PCH_AcVoltageBN", "value": 120, "textValue": "", "boolValue": False, "timestamp": 0},
            {"name": "PCH_AcVoltageAB", "value": 240, "textValue": "", "boolValue": False, "timestamp": 0},
            {"name": "PCH_BatteryPower", "value": 0, "textValue": "", "boolValue": False, "timestamp": 0},
            {"name": "PCH_AcMode", "value": 0, "textValue": "AC_Connected", "boolValue": False, "timestamp": 0},
        ], "activeAlerts": []}],
        "bms": [
            {"signals": [
                {"name": "BMS_nominalEnergyRemaining", "value": 10.0, "textValue": "", "boolValue": False, "timestamp": 0},
                {"name": "BMS_nominalFullPackEnergy", "value": 13.5, "textValue": "", "boolValue": False, "timestamp": 0},
            ], "activeAlerts": []},
        ],
        "hvp": [
            {"partNumber": "1707000-11-J", "serialNumber": "TG12000000001Z", "signals": [], "activeAlerts": []},
        ],
        "baggr": [{"signals": [], "activeAlerts": []}],
    }
})

BATTERY_BLOCKS = [
    {
        "vin": LEADER_DIN,
        "type": "Powerwall3",
        "battery_expansions": [
            {"din": EXPANSION_DIN},
        ],
    },
    {
        "vin": FOLLOWER1_DIN,
        "type": "Powerwall3",
        "battery_expansions": [],
    },
    {
        "vin": FOLLOWER2_DIN,
        "type": "Powerwall3",
        "battery_expansions": [],
    },
]


@pytest.fixture
def mock_v1r_tedapi():
    """Create a TEDAPI v1r instance with caches pre-seeded (3 battery blocks)."""
    with patch('pypowerwall.tedapi.TEDAPI.connect', return_value=LEADER_DIN), \
         patch('pypowerwall.tedapi.tedapi_v1r.TEDAPIv1r.__init__', return_value=None):
        api = TEDAPI(
            gw_pwd="", v1r=True, password="test", rsa_key_path="/dev/null",
            pwcacheexpire=300, pwconfigexpire=300,
        )
    api.din = LEADER_DIN
    # Seed config and components caches — get_pw3_vitals delegates to these
    api.pwcache["config"] = {"battery_blocks": BATTERY_BLOCKS}
    api.pwcachetime["config"] = time.time()
    api.pwcache["components"] = {"components": {}}
    api.pwcachetime["components"] = time.time()
    return api


class TestV1rFollowerSkip:
    """Tests for v1r follower data duplication fix."""

    def test_get_pw3_vitals_skips_followers(self, mock_v1r_tedapi):
        """Only leader-DIN-keyed entries should appear in vitals."""
        api = mock_v1r_tedapi
        with patch.object(api, '_post_tedapi', return_value=b'mock') as mock_post, \
             patch.object(api, '_parse_v1r_query_response', return_value=LEADER_PAYLOAD):
            result = api.get_pw3_vitals()

        assert result is not None
        # Leader entries present
        assert f"PVAC--{LEADER_DIN}" in result
        assert f"PVS--{LEADER_DIN}" in result
        assert f"TEPINV--{LEADER_DIN}" in result
        assert f"TEPOD--{LEADER_DIN}" in result
        # Expansion pack TEPOD present (from leader's battery_expansions)
        assert f"TEPOD--{EXPANSION_DIN}" in result
        # Follower entries must NOT be present
        for follower in (FOLLOWER1_DIN, FOLLOWER2_DIN):
            assert f"PVAC--{follower}" not in result
            assert f"PVS--{follower}" not in result
            assert f"TEPINV--{follower}" not in result
            assert f"TEPOD--{follower}" not in result

    def test_post_tedapi_called_once_for_leader(self, mock_v1r_tedapi):
        """_post_tedapi should be called exactly once (leader only), not 3 times."""
        api = mock_v1r_tedapi
        with patch.object(api, '_post_tedapi', return_value=b'mock') as mock_post, \
             patch.object(api, '_parse_v1r_query_response', return_value=LEADER_PAYLOAD):
            api.get_pw3_vitals()

        assert mock_post.call_count == 1

    def test_get_pw3_vitals_logs_follower_skip(self, mock_v1r_tedapi, caplog):
        """Debug log should mention skipping each follower."""
        api = mock_v1r_tedapi
        with patch.object(api, '_post_tedapi', return_value=b'mock'), \
             patch.object(api, '_parse_v1r_query_response', return_value=LEADER_PAYLOAD), \
             caplog.at_level(logging.DEBUG, logger="pypowerwall.tedapi"):
            api.get_pw3_vitals()

        log_text = caplog.text
        assert "Skipping follower" in log_text
        assert FOLLOWER1_DIN in log_text
        assert FOLLOWER2_DIN in log_text

    def test_get_battery_block_returns_none_for_follower(self, mock_v1r_tedapi):
        """get_battery_block() should return None for a follower DIN in v1r mode."""
        api = mock_v1r_tedapi
        result = api.get_battery_block(din=FOLLOWER1_DIN)
        assert result is None

    def test_wifi_mode_queries_all_blocks(self):
        """With v1r=False, _post_tedapi should be called once per battery block."""
        with patch('pypowerwall.tedapi.TEDAPI.connect', return_value=LEADER_DIN):
            api = TEDAPI("test_password", pwcacheexpire=300, pwconfigexpire=300)
        api.din = LEADER_DIN
        api.v1r = False
        api.pwcache["config"] = {"battery_blocks": BATTERY_BLOCKS}
        api.pwcachetime["config"] = time.time()
        api.pwcache["components"] = {"components": {}}
        api.pwcachetime["components"] = time.time()

        # Mock _post_tedapi and the protobuf parsing path (non-v1r)
        from pypowerwall.tedapi import tedapi_pb2
        real_message_cls = tedapi_pb2.Message

        def fake_post_tedapi(data, **kwargs):
            resp = real_message_cls()
            resp.message.payload.recv.text = LEADER_PAYLOAD
            return resp.SerializeToString()

        with patch.object(api, '_post_tedapi', side_effect=fake_post_tedapi) as mock_post:
            api.get_pw3_vitals()

        # Should be called 3 times — once per battery block
        assert mock_post.call_count == 3


class TestPW3NullSolarSignals:
    """Regression tests for PW3 systems without solar panels (PCH_PvVoltage*/PvCurrent* = None)."""

    def test_get_pw3_vitals_none_pv_signals_no_raise(self, mock_v1r_tedapi):
        """get_pw3_vitals() must not raise TypeError when PV voltage/current signals are None."""
        api = mock_v1r_tedapi
        with patch.object(api, '_post_tedapi', return_value=b'mock'), \
             patch.object(api, '_parse_v1r_query_response', return_value=NONE_SOLAR_PAYLOAD):
            result = api.get_pw3_vitals()

        assert result is not None

    def test_get_pw3_vitals_none_pv_signals_reported_as_zero(self, mock_v1r_tedapi):
        """PV measured voltage, current, and power must be 0 when signal values are None."""
        api = mock_v1r_tedapi
        with patch.object(api, '_post_tedapi', return_value=b'mock'), \
             patch.object(api, '_parse_v1r_query_response', return_value=NONE_SOLAR_PAYLOAD):
            result = api.get_pw3_vitals()

        pvac = result[f"PVAC--{LEADER_DIN}"]
        assert pvac["PVAC_PVMeasuredVoltage_A"] == 0
        assert pvac["PVAC_PVCurrent_A"] == 0
        assert pvac["PVAC_PVMeasuredPower_A"] == 0