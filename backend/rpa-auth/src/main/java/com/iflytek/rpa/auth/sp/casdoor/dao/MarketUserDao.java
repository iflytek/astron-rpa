package com.iflytek.rpa.auth.sp.casdoor.dao;

import com.baomidou.mybatisplus.core.metadata.IPage;
import com.iflytek.rpa.auth.core.entity.GetDeployedUserListDto;
import com.iflytek.rpa.auth.core.entity.GetMarketUserByPhoneForOwnerDto;
import com.iflytek.rpa.auth.core.entity.GetMarketUserListDto;
import com.iflytek.rpa.auth.core.entity.GetUserUnDeployedDto;
import com.iflytek.rpa.auth.core.entity.MarketDto;
import com.iflytek.rpa.auth.core.entity.RobotExecute;
import java.util.List;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

/**
 * 市场用户数据访问接口（访问RPA业务数据库）
 * 注意：此接口的方法访问rpa数据库的app_market_user表
 *
 * @author Auto Generated
 * @create 2025/12/11
 */
@Mapper
public interface MarketUserDao {

    /**
     * 获取市场用户列表（分页）- 仅查询rpa数据库的app_market_user表
     *
     * @param page 分页对象
     * @param dto 查询条件
     * @return 市场用户分页列表（仅包含市场用户基本信息，不包含用户详细信息）
     */
    IPage<MarketDto> getMarketUserListFromRpa(
            IPage<MarketDto> page, @Param("dto") GetMarketUserListDto dto);

    /**
     * 获取市场下已存在的用户ID列表
     *
     * @param marketId 市场ID
     * @return 用户ID列表
     */
    List<String> getExistingUserIdsByMarketId(@Param("marketId") String marketId);

    /**
     * 获取应用已部署用户列表 - 查询rpa数据库的robot_execute表（用户信息在Service层补充）
     *
     * @param dto 查询条件
     * @return 已部署用户列表
     */
    List<RobotExecute> getDeployedUserListWithoutTenantId(@Param("dto") GetDeployedUserListDto dto);

    /**
     * 获取应用未部署用户列表 - 市场成员中尚未部署该应用的用户
     *
     * @param dto 查询条件
     * @return 未部署用户列表
     */
    List<MarketDto> getUserUnDeployed(@Param("dto") GetUserUnDeployedDto dto);

    /**
     * 市场成员列表（移交所有权选人用）- 查询rpa数据库的app_market_user表，排除指定用户
     * （用户手机号/姓名过滤在Service层通过casdoor补充）
     *
     * @param dto 查询条件
     * @return 市场成员列表
     */
    List<MarketDto> getMarketUserByPhoneForOwner(@Param("dto") GetMarketUserByPhoneForOwnerDto dto);
}

