package com.platform.reference.iam.authorization;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.stream.IntStream;

import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.user.api.dto.UserSummary;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.GrantOperationStore.Entry;
import com.platform.reference.iam.authorization.GrantService.Target;
import org.junit.jupiter.api.Test;
import org.springframework.dao.QueryTimeoutException;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.capability.permission.api.enums.PermissionAction.*;
import static com.platform.reference.iam.authorization.GrantHistoryFilter.ALL;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

/** 独立于 SQL 的计数、定位和披露时点。真实存储顺序、连接与提交时序另在实库核对。 */
class GrantHistoryReaderTest extends GrantHistoryFixture {
    /** 第 21 个可见目标恰为第二页首人。失去目录权仅移除摘要，不删除仍可查的解除回执。 */
    @Test
    void countsVisibleRecordsThenEnrichesOnlyTheRequestedPage() {
        var allowed = Set.of(USER_ROLES, USER_DIRECTORY_READ);
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(allowed).thenReturn(allowed)
                .thenReturn(Set.of(USER_ROLES));
        var rows = IntStream.rangeClosed(11, 32).mapToObj(this::entry).toList();
        members(List.of(11L));
        catalog(Map.of(9L, Optional.of(ROLE)));
        when(users.userSummaries(List.of(32L))).thenReturn(Map.of(32L, Optional.of(
                new UserSummary(32L, "worker", "员工", AccountStatus.NORMAL))));
        var result = operations(List.of(rows)).countHistory(ALL, 2, true);
        assertThat(result.total()).isEqualTo(21);
        assertThat(result.pages()).isEqualTo(2);
        assertThat(result.page().items()).extracting(item -> item.receipt().target().subjectId()).containsExactly("32");
        assertThat(result.page().hasNext()).isFalse();
        assertThat(result.page().currentUsers()).isEmpty();
        verify(users).userSummaries(List.of(32L));
        verifyNoMoreInteractions(users);
        verify(eligibility, times(2)).effectiveRoles(GLOBAL, ACTOR);
        verify(eligibility, times(3)).matchedPermissions(GLOBAL, HISTORY_CODES);
    }

    /** 本页即使无人员或已越界，其他页动作减少、增加或管理角色变动也要废弃本次结果。 */
    @Test
    void rechecksTheEntireVisibleScopeIncludingEmptyAndOutOfRangeResults() {
        members(List.of(11L));
        var operation = operations(List.of(List.of(entry(11)), List.of(entry(11)), List.of(entry(11))));
        var initial = Set.of(USER_ROLES, USER_READ);
        for (var changed : List.of(Set.of(USER_ROLES), Set.of(USER_ROLES, USER_READ, ROLE_ENABLE))) {
            when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(initial).thenReturn(changed);
            assertThatThrownBy(() -> operation.countHistory(ALL, 99, false)).isInstanceOf(GrantOperationConflict.class);
        }
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of()).thenReturn(Set.of(USER_ROLES));
        assertThatThrownBy(() -> operation.countHistory(ALL, 1, false)).isInstanceOf(GrantOperationConflict.class);
        var other = new PermissionRole(99, GLOBAL, SYSTEM_ADMIN, "管理员", null, true);
        when(eligibility.effectiveRoles(GLOBAL, ACTOR)).thenReturn(List.of(ADMIN)).thenReturn(List.of(other));
        assertThatThrownBy(() -> operation.countHistory(ALL, 99, false)).isInstanceOf(GrantOperationConflict.class);
        assertThat(statements).isEqualTo(3);
        verifyNoInteractions(users);
    }

    /** 条件不匹配的锚点不得退回首页。有动作、无动作两种定位失效均不读取后续流水。 */
    @Test
    void rejectsAChangedAnchorWithoutContinuing() {
        var row = entry(11);
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(USER_ROLES));
        var later = new GrantHistoryFilter(LocalDate.of(2026, 12, 20), null, REVOKE_ROLE);
        var other = new GrantHistoryFilter(null, null, ASSIGN_ROLE);
        var operation = operations(List.of(List.of(row)));
        for (var filter : List.of(later, other)) {
            assertThatThrownBy(() -> operation.history(filter, "C" + row.id(), false))
                    .isInstanceOf(GrantOperationConflict.class);
        }
        assertThat(statements).isEqualTo(1);
        verifyNoInteractions(management, users);
    }

    /** 非法页号在核权前终止。中断时绝不继续下一批或输出局部计数。 */
    @Test
    void stopsOnInvalidPageOrInterruption() {
        var operation = operations(List.of());
        for (long page : List.of(0L, -1L, 461168601842738792L, Long.MAX_VALUE)) {
            assertThatThrownBy(() -> operation.countHistory(ALL, page, false)).isInstanceOf(CoreException.class);
        }
        verifyNotRead();
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(USER_ROLES));
        Thread.currentThread().interrupt();
        try {
            assertThatThrownBy(() -> operation.countHistory(ALL, 1, true)).isInstanceOf(QueryTimeoutException.class);
            assertThat(Thread.currentThread().isInterrupted()).isTrue();
        } finally {
            Thread.interrupted();
        }
        assertThat(statements).isZero();
        assertThat(boundaries).isZero();
        verifyNoInteractions(management, users);
    }

    /** 只核本次选择的方向。无动作时不借用历史定位，也不因查询为空而失去末次核权。 */
    @Test
    void refusesToReadOutsideTheSelectedActions() {
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(USER_ROLES)).thenReturn(Set.of(ROLE_ENABLE));
        var filter = new GrantHistoryFilter(null, null, ASSIGN_ROLE);
        var result = operations(List.of()).countHistory(filter, 461168601842738791L, false);
        assertThat(result.total()).isZero();
        assertThat(result.page().items()).isEmpty();
        assertThat(result.page().currentUsers()).isNull();
        verify(eligibility, times(2)).effectiveRoles(GLOBAL, ACTOR);
        assertThat(statements).isZero();
        assertThat(boundaries).isZero();
        verifyNoInteractions(management, users);
    }

    /** 物理位置较晚但当前已无权查证定位项，不能返回其后仍有权查看的条目。 */
    @Test
    void rejectsHiddenAnchorsWhenRecounting() {
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(USER_ROLES));
        members(List.of(11L));
        catalog(Map.of(9L, Optional.of(ROLE)));
        var older = entry(11);
        boundary = entry(12);
        var operation = operations(List.of(List.of(older), List.of(older, entry(10))));
        assertThatThrownBy(() -> operation.history("C" + older.id(), true))
                .isInstanceOf(GrantOperationConflict.class);
        assertThat(boundaries).isOne();
        assertThat(statements).isEqualTo(2);
        verifyNoInteractions(users);
    }

    /** 前方受保护或不符合条件的记录不占名额。同微秒落在索引键之后须从头核对顺位。 */
    @Test
    void locatesTheAuthorizedAnchorAfterExcludedRows() {
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(USER_ROLES));
        members(List.of(13L));
        catalog(Map.of(9L, Optional.of(ROLE)));
        var anchor = entry(11);
        boundary = entry(12);
        var operation = operations(List.of(List.of(anchor), List.of(entry(13), entry(12), anchor, entry(10))));
        var result = operation.history("C" + anchor.id(), false);
        assertThat(result.items()).extracting(item -> item.receipt().target().subjectId()).containsExactly("10");
        assertThat(result.hasNext()).isFalse();
        assertThat(boundaries).isOne();
        assertThat(statements).isEqualTo(2);
    }

    /** 取得定位键时仍核对目标，不能把索引证明当成授权。首次恢复及精确查阅无此开销。 */
    @Test
    void provesOnlyTheRankOnTheIndexedPath() {
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(USER_ROLES));
        members(List.of(12L));
        catalog(Map.of(9L, Optional.of(ROLE)));
        boundary = entry(12);
        var operation = operations(List.of(List.of(), List.of(), List.of(boundary), List.of(entry(11))));
        assertThat(operation.history(null, false).items()).isEmpty();
        assertThat(operation.countHistory(ALL, 1, false).total()).isZero();
        assertThat(boundaries).isZero();
        assertThatThrownBy(() -> operation.history("C" + boundary.id(), false))
                .isInstanceOf(GrantOperationConflict.class);
        assertThat(boundaries).isOne();
        assertThat(statements).isEqualTo(4);
        verifyNoInteractions(users);
    }

    /** 待核独立于筛选条件，不能把终态定位当作待核续页。 */
    @Test
    void handlesOnlyActiveAnchorsInRecovery() {
        var operation = operations(List.of(List.of()));
        assertThatThrownBy(() -> operation.pending("C" + entry(12).id(), false)).isInstanceOf(CoreException.class);
        verifyNotRead();
        when(eligibility.matchedPermissions(GLOBAL, HISTORY_CODES)).thenReturn(Set.of(USER_ROLES));
        assertThat(operation.pending(null, false).items()).isEmpty();
        assertThat(boundaries).isZero();
        assertThat(statements).isOne();
    }

    private Entry entry(int id) {
        return row(id, new Target(REVOKE_ROLE, (long) id, 9L, null));
    }
}
