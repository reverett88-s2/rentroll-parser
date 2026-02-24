# Rent Roll Parsing Report

**Source:** `tests\fixtures\simple_onerow.csv`  
**Generated:** 2026-02-24 16:21:23  
**Elapsed:** 0.01s  

## Event Counts

- INFO: 18
- WARN: 0
- ERROR: 0

## Pipeline Events

### CLI

ℹ️ **Level.INFO**: Parsing: tests\fixtures\simple_onerow.csv

### IO

ℹ️ **Level.INFO**: Reading CSV file

### Mapping

ℹ️ **Level.INFO**: Mapped 13 fields from 13 headers
ℹ️ **Level.INFO**:   'unit_id' → 'Unit' (score=1.00)
ℹ️ **Level.INFO**:   'floorplan' → 'Floorplan' (score=1.00)
ℹ️ **Level.INFO**:   'beds' → 'Beds' (score=1.00)
ℹ️ **Level.INFO**:   'baths' → 'Baths' (score=1.00)
ℹ️ **Level.INFO**:   'sqft' → 'Sq Ft' (score=1.00)
ℹ️ **Level.INFO**:   'unit_status' → 'Status' (score=1.00)
ℹ️ **Level.INFO**:   'tenant_name' → 'Tenant Name' (score=1.00)
ℹ️ **Level.INFO**:   'lease_start' → 'Lease Start' (score=1.00)
ℹ️ **Level.INFO**:   'lease_end' → 'Lease End' (score=1.00)
ℹ️ **Level.INFO**:   'market_rent' → 'Market Rent' (score=1.00)
ℹ️ **Level.INFO**:   'base_rent' → 'Base Rent' (score=1.00)
ℹ️ **Level.INFO**:   'pet_rent' → 'Pet Rent' (score=1.00)
ℹ️ **Level.INFO**:   'parking' → 'Parking' (score=1.00)
ℹ️ **Level.INFO**: Extracted 8 units, 11 charges

### Validation

ℹ️ **Level.INFO**: 0 exceptions found
