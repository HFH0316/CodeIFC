"""Compatibility entry point for the cost calculation now reported in Table 7."""

if __package__:
    from .recompute_table7 import main, recompute
else:
    from recompute_table7 import main, recompute


if __name__ == "__main__":
    main()
