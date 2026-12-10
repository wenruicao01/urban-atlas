
{{ config(materialized='view') }}

with rental_history as (

    select
        a.rental_area,
        a.rental_region,
        p.property_type,
        p.bedrooms,
        f.quarter,
        f.lease_count,
        f.median_rent

    from {{ ref('fact_rent') }} f

    join {{ ref('dim_rental_area') }} a
        on f.rental_area_id = a.rental_area_id

    join {{ ref('dim_property_type') }} p
        on f.property_type_id = p.property_type_id

)

select
    current_year.rental_area,
    current_year.rental_region,
    current_year.property_type,
    current_year.bedrooms,
    current_year.quarter,
    current_year.lease_count,
    current_year.median_rent,
    previous_year.median_rent as previous_year_rent,

    round(
        (
            (current_year.median_rent - previous_year.median_rent)
            / nullif(previous_year.median_rent, 0)
        ) * 100,
        2
    ) as yoy_change_pct

from rental_history current_year
left join rental_history previous_year
    on current_year.rental_area = previous_year.rental_area
    and current_year.property_type = previous_year.property_type
    and current_year.bedrooms = previous_year.bedrooms
    and previous_year.quarter = current_year.quarter - interval '1 year'
