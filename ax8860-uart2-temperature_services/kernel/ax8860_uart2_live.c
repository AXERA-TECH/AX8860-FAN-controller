// SPDX-License-Identifier: GPL-2.0-only
#include <linux/init.h>
#include <linux/module.h>
#include <linux/of.h>
#include "overlay_data.h"

static int overlay_id = -1;

static int __init ax8860_uart2_live_init(void)
{
    int ret;

    ret = of_overlay_fdt_apply(uart2_overlay, sizeof(uart2_overlay),
                               &overlay_id, NULL);
    if (ret && overlay_id >= 0) {
        int remove_ret = of_overlay_remove(&overlay_id);

        if (remove_ret)
            pr_err("UART2 overlay cleanup failed: %d\n", remove_ret);
    }

    return ret;
}

static void __exit ax8860_uart2_live_exit(void)
{
    int ret = of_overlay_remove(&overlay_id);

    if (ret)
        pr_err("UART2 overlay removal failed: %d\n", ret);
}

module_init(ax8860_uart2_live_init);
module_exit(ax8860_uart2_live_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Temporary AX8860P UART2 device-tree overlay");
