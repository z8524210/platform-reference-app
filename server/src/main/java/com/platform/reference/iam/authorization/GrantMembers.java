package com.platform.reference.iam.authorization;

import java.util.ArrayList;
import java.util.Collection;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.PriorityQueue;
import java.util.TreeMap;
import java.util.function.Consumer;

import com.platform.capability.permission.api.dto.RoleMemberCursor;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.core.exception.CoreException;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;

/** 按主键归并已授权的角色成员流。只保留每个角色的一页和下一批的归属，不保存账户全集。 */
final class GrantMembers {
    static final int BATCH = 100;
    static final int MAX_RELATIONS = 10_000;
    private final ConfiguredPermissions configured;
    private final GrantService.Target target;
    private final int limit;

    /** 每次预览和提交独立创建，批长只影响读取次数。 */
    GrantMembers(ConfiguredPermissions configured, GrantService.Target target, int limit) {
        if (limit < 1 || limit > BATCH) {
            throw new IllegalArgumentException("无效成员批长");
        }
        this.configured = configured;
        this.target = target;
        this.limit = limit;
    }

    /** 先取完当前主体的全部来源再交付，批界不得把一个人切开。 */
    void scan(Collection<Long> roles, Consumer<Map<Long, List<Long>>> consume) {
        var heads = new PriorityQueue<>(Comparator.comparingLong(Stream::subject).thenComparingLong(s -> s.role));
        // 多角色时将约一万条的驻留预算分给各游标，至少为每个角色保留当前头部。
        int pageSize = Math.min(limit, Math.max(1, MAX_RELATIONS / Math.max(1, roles.size())));
        for (long role : roles) {
            var stream = new Stream(role, pageSize);
            if (stream.advance()) {
                heads.add(stream);
            }
        }
        var batch = new TreeMap<Long, List<Long>>();
        int relations = 0;
        while (!heads.isEmpty()) {
            long subject = heads.element().subject();
            var related = new ArrayList<Long>();
            do {
                var stream = heads.remove();
                // 本批 P3 关系是 P1 必须返回的子集，一旦超限就不能再物化后续归属。
                if (++relations > MAX_RELATIONS) {
                    throw new CoreException(PermissionErrorCode.STORAGE_FAILURE,
                            new IllegalStateException("单批权限配置超过10000条关系，须核查关联规模"));
                }
                related.add(stream.role);
                if (stream.advance()) {
                    heads.add(stream);
                }
            } while (!heads.isEmpty() && heads.element().subject() == subject);
            batch.put(subject, List.copyOf(related));
            if (batch.size() == limit || heads.isEmpty()) {
                consume.accept(batch);
                relations = 0;
                batch = new TreeMap<>();
            }
        }
    }

    /** 单角色有序游标。末页不探尾，续查必须从同一角色上一页尾之后开始。 */
    private final class Stream {
        private final long role;
        private final int pageSize;
        private RoleMemberCursor after;
        private List<Long> page;
        private int index;

        /** 每个角色独立从头开始。 */
        Stream(long role, int pageSize) {
            this.role = role;
            this.pageSize = pageSize;
        }

        /** 仅非空且已定位的流进入队列。 */
        long subject() {
            return page.get(index);
        }

        /** 页内严格递增，验证跨页边界和每个续查位置。 */
        boolean advance() {
            if (page != null) {
                if (++index < page.size()) {
                    return true;
                }
                if (after == null) {
                    return false;
                }
            }
            var result = configured.members(target, role, after, pageSize);
            page = result.subjectIds();
            if (page.size() > pageSize || (after != null && page.isEmpty())) {
                throw invalid();
            }
            long last = after == null ? 0 : after.afterSubjectId();
            for (long subject : page) {
                if (subject <= last) {
                    throw invalid();
                }
                last = subject;
            }
            after = result.next();
            if (after != null && (page.size() != pageSize || !GLOBAL.equals(after.scope())
                    || after.roleId() != role || after.afterSubjectId() != last)) {
                throw invalid();
            }
            index = 0;
            return !page.isEmpty();
        }
    }

    /** 无法证明完整时整次拒绝，不能以已累计的数量生成确认。 */
    static CoreException invalid() {
        return new CoreException(PermissionErrorCode.STORAGE_FAILURE);
    }
}

