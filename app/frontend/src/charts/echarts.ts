// ECharts 6 with only the parts we use (spec §2.2, §11.6).
import * as echarts from 'echarts/core';
import { BarChart, CustomChart, LineChart, MapChart } from 'echarts/charts';
import { AriaComponent, GraphicComponent, GridComponent, MarkAreaComponent, MarkLineComponent, MarkPointComponent, TooltipComponent } from "echarts/components";
import { AxisBreak, LabelLayout } from 'echarts/features';
import { CanvasRenderer } from 'echarts/renderers';

echarts.use([BarChart, CustomChart, LineChart, MapChart, AriaComponent, GraphicComponent, GridComponent, MarkAreaComponent, MarkLineComponent,
  MarkPointComponent, TooltipComponent, AxisBreak, LabelLayout, CanvasRenderer]);

export { echarts };
export type EChartsOption = echarts.EChartsCoreOption;
export const FONT = "'Onest', system-ui, sans-serif";

if (import.meta.env.DEV) (window as unknown as { __echarts: typeof echarts }).__echarts = echarts;
