with trend_data as (
    select rental_region, rental_area, property_type, bedrooms,
           quarter, lease_count, median_rent
    from {{ ref('mart_rent_trends') }}
),
source_data as (
    select rental_region, rental_area, property_type, bedrooms,
           quarter, lease_count, median_rent
    from {{ source('raw_rental', 'stg_rent_v2') }}
)
(select * from source_data except all select * from trend_data)
union all
(select * from trend_data except all select * from source_data)
