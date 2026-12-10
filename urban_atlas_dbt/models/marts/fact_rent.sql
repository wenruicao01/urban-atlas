
{{ config(materialized='table') }}

with rental_data as (

    select
        rental_area,
        property_type,
        bedrooms,
        quarter,
        lease_count,
        median_rent
    from {{ ref('stg_rental_data') }}

),

fact as (

    select
        md5(rental_area) as rental_area_id,

        md5(
            property_type || ':' || bedrooms::text
        ) as property_type_id,

        quarter,
        lease_count,
        median_rent

    from rental_data

)

select * from fact
