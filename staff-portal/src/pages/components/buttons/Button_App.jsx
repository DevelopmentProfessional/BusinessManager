import React from "react";
import SharedButtonApp from "../../../../../Shared/components/buttons/Button_App";
import useViewMode from "../../../services/useViewMode";

export default function Button_App(props) {
  const { isTrainingMode } = useViewMode();
  return <SharedButtonApp {...props} trainingMode={isTrainingMode} />;
}
