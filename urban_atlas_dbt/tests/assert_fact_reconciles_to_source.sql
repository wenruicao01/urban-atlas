-- EXCEPT ALL compares both row multiplicity and NULLs, rather than only counts.
with fact_with_labels as (
    select a.rental_region, a.rental_area, p.property_type, p.bedrooms,
           f.quarter, f.lease_count, f.median_rent
    from {{ ref('fact_rent') }} f
    join {{ ref('dim_rental_area') }} a using (rental_area_id)
    join {{ ref('dim_property_type') }} p using (property_type_id)
),
source_data as (
    select rental_region, rental_area, property_type, bedrooms,
           quarter, lease_count, median_rent
    from {{ source('raw_rental', 'stg_rent_v2') }}
)
(select * from source_data except all select * from fact_with_labels)
union all
(select * from fact_with_labels except all select * from source_data)
