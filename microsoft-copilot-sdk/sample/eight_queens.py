def solve_n_queens(n=8):
    """Return all solutions; each is a list where index=row, value=column."""
    solutions = []
    cols, diag1, diag2 = set(), set(), set()
    placement = []

    def backtrack(row):
        if row == n:
            solutions.append(placement[:])
            return
        for c in range(n):
            if c in cols or (row - c) in diag1 or (row + c) in diag2:
                continue
            cols.add(c); diag1.add(row - c); diag2.add(row + c)
            placement.append(c)
            backtrack(row + 1)
            placement.pop()
            cols.remove(c); diag1.remove(row - c); diag2.remove(row + c)

    backtrack(0)
    return solutions


def print_board(solution):
    n = len(solution)
    for c in solution:
        print(" ".join("Q" if i == c else "." for i in range(n)))


if __name__ == "__main__":
    sols = solve_n_queens(8)
    print(f"{len(sols)} solutions found. First one:")
    print_board(sols[0])
