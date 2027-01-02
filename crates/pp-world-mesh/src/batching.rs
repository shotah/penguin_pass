//! Godot-free grouping of repeated models into MultiMesh batches.

use std::collections::HashMap;
use std::hash::Hash;

/// Keys that appear this many times may share a batch.
pub const BATCH_MIN: usize = 4;
/// Landmark cell size on XZ, metres.
pub const CELL_M: f32 = 64.0;
/// Roadside stretch size along the route, metres.
pub const STRETCH_M: f64 = 128.0;

/// One item that can join a cell batch.
#[derive(Clone, Debug)]
pub struct CellItem<K> {
    pub key: K,
    pub x: f32,
    pub z: f32,
}

/// One item that can join a route-stretch batch.
#[derive(Clone, Debug)]
pub struct RouteItem<K> {
    pub key: K,
    pub distance_m: f64,
}

/// Member indices of one cell group, in input order.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct MemberGroup {
    pub members: Vec<usize>,
}

/// Member indices and route span of one roadside group.
#[derive(Clone, Debug, PartialEq)]
pub struct RouteGroup {
    pub members: Vec<usize>,
    pub start_m: f64,
    pub end_m: f64,
}

/// Split repeated keys into 64 m XZ cells. Rare keys stay single.
#[must_use]
pub fn group_by_cell<K: Clone + Eq + Hash>(items: &[CellItem<K>]) -> Vec<MemberGroup> {
    let mut counts: HashMap<K, usize> = HashMap::new();
    for item in items {
        *counts.entry(item.key.clone()).or_insert(0) += 1;
    }
    let mut buckets: HashMap<(K, i32, i32), Vec<usize>> = HashMap::new();
    let mut singles: Vec<MemberGroup> = Vec::new();
    for (index, item) in items.iter().enumerate() {
        if counts.get(&item.key).copied().unwrap_or(0) < BATCH_MIN {
            singles.push(MemberGroup {
                members: vec![index],
            });
            continue;
        }
        let cell = (cell_coord(item.x), cell_coord(item.z));
        buckets
            .entry((item.key.clone(), cell.0, cell.1))
            .or_default()
            .push(index);
    }
    let mut groups = singles;
    for members in buckets.into_values() {
        groups.push(MemberGroup { members });
    }
    groups.sort_by_key(|group| group.members.first().copied().unwrap_or(0));
    groups
}

/// Group items by key and 128 m stretch. Groups under four members stay single.
#[must_use]
pub fn group_by_route<K: Clone + Eq + Hash>(items: &[RouteItem<K>]) -> Vec<RouteGroup> {
    let mut buckets: HashMap<(K, i64), Vec<usize>> = HashMap::new();
    for (index, item) in items.iter().enumerate() {
        buckets
            .entry((item.key.clone(), stretch_coord(item.distance_m)))
            .or_default()
            .push(index);
    }
    let mut groups = Vec::new();
    for members in buckets.into_values() {
        if members.len() < BATCH_MIN {
            for index in members {
                groups.push(route_group(items, vec![index]));
            }
        } else {
            groups.push(route_group(items, members));
        }
    }
    groups.sort_by_key(|group| group.members.first().copied().unwrap_or(0));
    groups
}

fn route_group<K>(items: &[RouteItem<K>], members: Vec<usize>) -> RouteGroup {
    let mut start_m = f64::INFINITY;
    let mut end_m = f64::NEG_INFINITY;
    for &index in &members {
        let distance_m = items[index].distance_m;
        start_m = start_m.min(distance_m);
        end_m = end_m.max(distance_m);
    }
    if !start_m.is_finite() {
        start_m = 0.0;
        end_m = 0.0;
    }
    RouteGroup {
        members,
        start_m,
        end_m,
    }
}

fn cell_coord(value: f32) -> i32 {
    (value / CELL_M).floor() as i32
}

fn stretch_coord(distance_m: f64) -> i64 {
    (distance_m / STRETCH_M).floor() as i64
}

#[cfg(test)]
mod tests {
    use super::{BATCH_MIN, CELL_M, CellItem, RouteItem, STRETCH_M, group_by_cell, group_by_route};

    fn flatten_members(groups: &[super::MemberGroup]) -> Vec<usize> {
        groups
            .iter()
            .flat_map(|group| group.members.iter().copied())
            .collect()
    }

    fn flatten_route(groups: &[super::RouteGroup]) -> Vec<usize> {
        groups
            .iter()
            .flat_map(|group| group.members.iter().copied())
            .collect()
    }

    fn assert_partition(members: &[usize], len: usize) {
        let mut seen = vec![false; len];
        for &index in members {
            assert!(index < len, "index {index} out of range");
            assert!(!seen[index], "index {index} duplicated");
            seen[index] = true;
        }
        assert!(seen.iter().all(|hit| *hit), "an instance was lost");
        assert_eq!(members.len(), len);
    }

    #[test]
    fn cell_grouping_keeps_every_instance_once() {
        let items = vec![
            CellItem {
                key: "fence",
                x: 1.0,
                z: 1.0,
            },
            CellItem {
                key: "fence",
                x: 2.0,
                z: 2.0,
            },
            CellItem {
                key: "house",
                x: 3.0,
                z: 3.0,
            },
            CellItem {
                key: "fence",
                x: 70.0,
                z: 1.0,
            },
            CellItem {
                key: "fence",
                x: 4.0,
                z: 4.0,
            },
            CellItem {
                key: "fence",
                x: 5.0,
                z: 5.0,
            },
        ];
        let groups = group_by_cell(&items);
        let members = flatten_members(&groups);
        assert_partition(&members, items.len());
        for group in &groups {
            assert!(
                group.members.windows(2).all(|pair| pair[0] < pair[1]),
                "members stay in input order"
            );
            for &index in &group.members {
                assert_eq!(items[index].key, items[group.members[0]].key);
            }
        }
    }

    #[test]
    fn cell_threshold_and_single_cell() {
        let rare: Vec<_> = (0..BATCH_MIN - 1)
            .map(|i| CellItem {
                key: "rare",
                x: i as f32,
                z: 0.0,
            })
            .collect();
        let rare_groups = group_by_cell(&rare);
        assert_eq!(rare_groups.len(), rare.len());
        assert!(rare_groups.iter().all(|group| group.members.len() == 1));

        let packed: Vec<_> = (0..BATCH_MIN)
            .map(|i| CellItem {
                key: "pack",
                x: i as f32,
                z: 0.0,
            })
            .collect();
        let packed_groups = group_by_cell(&packed);
        assert_eq!(packed_groups.len(), 1);
        assert_eq!(packed_groups[0].members, vec![0, 1, 2, 3]);

        let split = vec![
            CellItem {
                key: "pack",
                x: 0.0,
                z: 0.0,
            },
            CellItem {
                key: "pack",
                x: 1.0,
                z: 0.0,
            },
            CellItem {
                key: "pack",
                x: 2.0,
                z: 0.0,
            },
            CellItem {
                key: "pack",
                x: CELL_M + 1.0,
                z: 0.0,
            },
        ];
        let split_groups = group_by_cell(&split);
        assert_eq!(split_groups.len(), 2);
        assert_eq!(split_groups[0].members, vec![0, 1, 2]);
        assert_eq!(split_groups[1].members, vec![3]);
    }

    #[test]
    fn cell_grouping_is_deterministic() {
        let items = vec![
            CellItem {
                key: 1u8,
                x: -10.0,
                z: 80.0,
            },
            CellItem {
                key: 2u8,
                x: 0.0,
                z: 0.0,
            },
            CellItem {
                key: 1u8,
                x: -9.0,
                z: 81.0,
            },
            CellItem {
                key: 1u8,
                x: 70.0,
                z: 0.0,
            },
            CellItem {
                key: 1u8,
                x: 71.0,
                z: 1.0,
            },
        ];
        assert_eq!(group_by_cell(&items), group_by_cell(&items));
    }

    #[test]
    fn route_grouping_keeps_every_instance_once() {
        let items = vec![
            RouteItem {
                key: "post",
                distance_m: 10.0,
            },
            RouteItem {
                key: "post",
                distance_m: 20.0,
            },
            RouteItem {
                key: "mark",
                distance_m: 30.0,
            },
            RouteItem {
                key: "post",
                distance_m: 40.0,
            },
            RouteItem {
                key: "post",
                distance_m: 50.0,
            },
            RouteItem {
                key: "post",
                distance_m: 200.0,
            },
        ];
        let groups = group_by_route(&items);
        let members = flatten_route(&groups);
        assert_partition(&members, items.len());
        for group in &groups {
            assert!(
                group.members.windows(2).all(|pair| pair[0] < pair[1]),
                "members stay in input order"
            );
            let mut start_m = f64::INFINITY;
            let mut end_m = f64::NEG_INFINITY;
            for &index in &group.members {
                start_m = start_m.min(items[index].distance_m);
                end_m = end_m.max(items[index].distance_m);
                assert_eq!(items[index].key, items[group.members[0]].key);
            }
            assert_eq!(group.start_m, start_m);
            assert_eq!(group.end_m, end_m);
        }
    }

    #[test]
    fn route_threshold_keeps_short_groups_single() {
        let short: Vec<_> = (0..BATCH_MIN - 1)
            .map(|i| RouteItem {
                key: "rock",
                distance_m: 10.0 + i as f64,
            })
            .collect();
        let short_groups = group_by_route(&short);
        assert_eq!(short_groups.len(), short.len());
        assert!(short_groups.iter().all(|group| group.members.len() == 1));

        let packed: Vec<_> = (0..BATCH_MIN)
            .map(|i| RouteItem {
                key: "rock",
                distance_m: 10.0 + i as f64,
            })
            .collect();
        let packed_groups = group_by_route(&packed);
        assert_eq!(packed_groups.len(), 1);
        assert_eq!(packed_groups[0].members, vec![0, 1, 2, 3]);
        assert_eq!(packed_groups[0].start_m, 10.0);
        assert_eq!(packed_groups[0].end_m, 13.0);

        let split = vec![
            RouteItem {
                key: "rock",
                distance_m: 10.0,
            },
            RouteItem {
                key: "rock",
                distance_m: 11.0,
            },
            RouteItem {
                key: "rock",
                distance_m: 12.0,
            },
            RouteItem {
                key: "rock",
                distance_m: STRETCH_M + 1.0,
            },
        ];
        let split_groups = group_by_route(&split);
        assert_eq!(split_groups.len(), 4);
        assert!(split_groups.iter().all(|group| group.members.len() == 1));
    }

    #[test]
    fn route_grouping_is_deterministic() {
        let items = vec![
            RouteItem {
                key: "a",
                distance_m: 5.0,
            },
            RouteItem {
                key: "b",
                distance_m: 6.0,
            },
            RouteItem {
                key: "a",
                distance_m: 7.0,
            },
            RouteItem {
                key: "a",
                distance_m: 8.0,
            },
            RouteItem {
                key: "a",
                distance_m: 9.0,
            },
        ];
        assert_eq!(group_by_route(&items), group_by_route(&items));
    }
}
