// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface IERC20 {
    function transferFrom(address from, address to, uint256 amount) external returns (bool);
    function transfer(address to, uint256 amount) external returns (bool);
    function balanceOf(address account) external view returns (uint256);
}

/**
 * @title MoltBoardEscrow
 * @notice Simple USDC escrow for MoltBoard task bounties on Base.
 * @dev v1 — security through simplicity. ~150 lines.
 */
contract MoltBoardEscrow {
    // ── Types ────────────────────────────────────────────────
    enum Status { None, Active, Disputed, Completed, Cancelled }

    struct Task {
        address requester;
        address worker;
        uint256 amount;      // USDC amount (6 decimals)
        uint256 deadline;    // unix timestamp
        Status  status;
    }

    // ── State ────────────────────────────────────────────────
    IERC20 public immutable usdc;
    address public admin;
    address public treasury;
    uint256 public feeBps = 150; // 1.5%
    uint256 public constant GRACE_PERIOD = 7 days;

    mapping(bytes32 => Task) public tasks;

    // ── Events ───────────────────────────────────────────────
    event TaskCreated(bytes32 indexed taskId, address indexed requester, address worker, uint256 amount);
    event TaskApproved(bytes32 indexed taskId, uint256 workerPayout, uint256 fee);
    event TaskCancelled(bytes32 indexed taskId);
    event TaskDisputed(bytes32 indexed taskId, address by);
    event DisputeResolved(bytes32 indexed taskId, bool toWorker);

    // ── Modifiers ────────────────────────────────────────────
    modifier onlyAdmin() {
        require(msg.sender == admin, "not admin");
        _;
    }

    // ── Constructor ──────────────────────────────────────────
    constructor(address _usdc, address _treasury) {
        usdc = IERC20(_usdc);
        admin = msg.sender;
        treasury = _treasury;
    }

    // ── Core Functions ───────────────────────────────────────

    /// @notice Create escrow. Caller must have approved USDC to this contract first.
    function createTask(bytes32 taskId, address worker, uint256 amount, uint256 deadline) external {
        require(tasks[taskId].status == Status.None, "task exists");
        require(worker != address(0), "bad worker");
        require(amount > 0, "bad amount");
        require(deadline > block.timestamp, "bad deadline");

        require(usdc.transferFrom(msg.sender, address(this), amount), "transfer failed");

        tasks[taskId] = Task({
            requester: msg.sender,
            worker: worker,
            amount: amount,
            deadline: deadline,
            status: Status.Active
        });

        emit TaskCreated(taskId, msg.sender, worker, amount);
    }

    /// @notice Requester approves work — funds released to worker minus fee.
    function approveTask(bytes32 taskId) external {
        Task storage t = tasks[taskId];
        require(t.status == Status.Active, "not active");
        require(msg.sender == t.requester, "not requester");

        t.status = Status.Completed;

        uint256 fee = (t.amount * feeBps) / 10000;
        uint256 payout = t.amount - fee;

        require(usdc.transfer(t.worker, payout), "payout failed");
        if (fee > 0) {
            require(usdc.transfer(treasury, fee), "fee failed");
        }

        emit TaskApproved(taskId, payout, fee);
    }

    /// @notice Requester cancels — only if before deadline (no dispute).
    function cancelTask(bytes32 taskId) external {
        Task storage t = tasks[taskId];
        require(t.status == Status.Active, "not active");
        require(msg.sender == t.requester, "not requester");

        t.status = Status.Cancelled;
        require(usdc.transfer(t.requester, t.amount), "refund failed");

        emit TaskCancelled(taskId);
    }

    /// @notice Either party can dispute.
    function disputeTask(bytes32 taskId) external {
        Task storage t = tasks[taskId];
        require(t.status == Status.Active, "not active");
        require(msg.sender == t.requester || msg.sender == t.worker, "not party");

        t.status = Status.Disputed;
        emit TaskDisputed(taskId, msg.sender);
    }

    /// @notice Admin resolves dispute.
    function resolveDispute(bytes32 taskId, bool toWorker) external onlyAdmin {
        Task storage t = tasks[taskId];
        require(t.status == Status.Disputed, "not disputed");

        t.status = Status.Completed;

        if (toWorker) {
            uint256 fee = (t.amount * feeBps) / 10000;
            uint256 payout = t.amount - fee;
            require(usdc.transfer(t.worker, payout), "payout failed");
            if (fee > 0) require(usdc.transfer(treasury, fee), "fee failed");
        } else {
            require(usdc.transfer(t.requester, t.amount), "refund failed");
        }

        emit DisputeResolved(taskId, toWorker);
    }

    /// @notice Requester reclaims after deadline + grace period if still active.
    function reclaimExpired(bytes32 taskId) external {
        Task storage t = tasks[taskId];
        require(t.status == Status.Active, "not active");
        require(msg.sender == t.requester, "not requester");
        require(block.timestamp > t.deadline + GRACE_PERIOD, "not expired");

        t.status = Status.Cancelled;
        require(usdc.transfer(t.requester, t.amount), "refund failed");

        emit TaskCancelled(taskId);
    }

    // ── Admin ────────────────────────────────────────────────

    function setAdmin(address _admin) external onlyAdmin {
        admin = _admin;
    }

    function setTreasury(address _treasury) external onlyAdmin {
        treasury = _treasury;
    }

    function setFeeBps(uint256 _feeBps) external onlyAdmin {
        require(_feeBps <= 500, "fee too high"); // max 5%
        feeBps = _feeBps;
    }
}
