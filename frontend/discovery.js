// Compute recommendations against the entire basket, including duplicate lines.
export function swapOptions(cart, original, candidates, mode) {
  const old = cart.items.find((i) => i.dish_id === original);
  if (!old) return [];
  return candidates
    .flatMap((d) => {
      const target = cart.items.find((i) => i.dish_id === d.dish_id);
      const delta = (d.price - old.price) * old.quantity;
      if (
        !d.eligible ||
        d.restaurant_id !== old.restaurant_id ||
        (old.veg_type === "veg" && d.veg_type !== "veg") ||
        d.dish_id === original ||
        old.quantity + (target?.quantity || 0) > 99 ||
        delta > cart.remaining ||
        (mode === "mild" && d.spice_level >= old.spice_level) ||
        (mode === "save" && delta >= 0)
      )
        return [];
      return [{ ...d, delta, total: cart.total + delta }];
    })
    .sort((a, b) =>
      mode === "save"
        ? a.delta - b.delta || b.rating - a.rating
        : b.spice_level - a.spice_level || a.delta - b.delta,
    );
}

export function menuMatches(
  dishes,
  { query, sort, mild, affordable },
  remaining,
) {
  const words = query.trim().toLowerCase().split(/\s+/);
  return dishes
    .filter(
      (d) =>
        d.eligible &&
        (!mild || d.spice_level <= 2) &&
        (!affordable || d.price <= remaining) &&
        words.every((w) => d.name.toLowerCase().includes(w)),
    )
    .sort((a, b) =>
      sort === "rating"
        ? b.rating - a.rating
        : sort === "price"
          ? a.price - b.price
          : a.eta_minutes - b.eta_minutes,
    );
}

export function dishMatches(groups, sort) {
  return groups
    .flatMap((r) =>
      r.matching_dishes.map((d) => ({
        ...d,
        restaurant: r.name,
        distance: r.distance_km,
      })),
    )
    .sort(
      (a, b) =>
        ({
          price: a.price - b.price,
          eta: a.eta_minutes - b.eta_minutes,
          rating: b.rating - a.rating,
          distance: a.distance - b.distance,
        })[sort] || a.price - b.price,
    );
}
