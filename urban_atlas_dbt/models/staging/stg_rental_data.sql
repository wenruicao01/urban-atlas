
-- Urban Atlas: Rental staging model
-- Source: PostgreSQL ETL V2 output

{{ config(materialized='view') }}

select
    rental_region,
    rental_area,
    property_type,
    bedrooms,
    quarter,
    lease_count,
    median_rent
from {{ source('raw_rental', 'stg_rent_v2') }}
